# People: generated avatars, populations and acted-out animation

**Status:** 📋 Planned (2026-11-07). Plan only, awaiting review. Nothing in it has been built, and four
facts it depends on are unconfirmed (see *Facts to confirm first*).

A game on this engine needs a hundred villagers that are not one villager drawn a hundred times, a
player's own avatar that follows their choices, and new animations that come from a person acting in
front of a camera. This plan covers four things that share a skeleton and a vocabulary:

1. A **description** of a person (age, gender, profession, wealth, build, colouring, hair, overrides), a
   **population sampler** that turns "100 commoners, 10% blonde, 20% brown, 2% red" into 100 exact
   descriptions, and a JSON schema an LLM can fill in.
2. A **generator** that turns a description into a game-ready rigged glTF that loads as an engine
   `CharacterModel`, in two modes: a unique figure, and a crowd member that shares geometry with others.
3. A **motion pipeline** that turns a video of a person into a clip on the same skeleton, played by every
   avatar.
4. An **editor**, `oglc-people-editor`, an OpenGLContext application where every slider and setting changes
   the figure on screen while an animation keeps playing, and where clips, including captured ones, are
   tried on the figure being edited.

The engine is the product (workspace `CLAUDE.md`): the demo is a market square of a hundred commoners,
and it calls the library.

**The setting is fantasy, and the clothing is what a modern audience expects of the medieval period, not
what the period wore.** Bare arms, plunging necklines, midriffs and armour on anyone are all valid. No
rule in the generator is historical or gendered: a garment is available to every body, and gender,
profession and wealth change only how likely a garment is to be drawn. The average commoner wears a
small set (a skirt or trousers, a long-sleeved dress or tunic), which keeps a crowd cheap to draw. Player
characters and named NPCs wear outfits built piece by piece, with any cut a garment's parameters allow.

**Humans are built first.** The description, the shape space and the kit carry a `folk` dimension from the
start, so that elves, dwarves, gnomes, halflings, orcs and tieflings arrive later as data records and
parts (milestone M8) without changing the design. Until then `folk` accepts only `human`. Every folk
shares the humanoid skeleton and the shape space, which is why every clip and garment will work on all of
them. Non-humanoid body plans and wings are not planned, and tails wait for a later change.

## The tests the finished work passes

```python
# 1. The request in the brief: exact quotas, correlated traits, deterministic.
people = Population(count=100, seed=7, region='english', rank='commoner',
                    hair_colour={'blonde': .10, 'brown': .20, 'red': .02, 'black': 'rest'}).sample()
assert Counter(p.hair_colour for p in people) == {'blonde': 10, 'brown': 20, 'red': 2, 'black': 68}
assert sum(p.hair_curl > .6 for p in people if p.hair_colour == 'red') >= 1   # 95% of red heads curl

# 2. A figure the engine already knows how to use.
model = CharacterModel.from_scene(build_figure(people[0]).scene())
model.play('walk')                       # the same clip names, the same VRM bones as hill-runner's

# 3. A whole market square.
crowd = people_crowd(people, context=ctx)    # a few draws, not a hundred

# 4. A new clip from a phone video, on every avatar.
#    oglc-motion capture shrug.mp4 --name shrug --out shrug.vrma
```

## What exists

| Piece | Where | Relevance |
|---|---|---|
| Quaternius Universal Base Characters (CC0) | `grass-clumps/character.py`, twig-bb figures (about 5,200 triangles), hill-runner's `runner.glb` | The current avatars: one male, one female, one build each |
| Quaternius Universal Animation Library clips (CC0) | `grass-clumps/ual/*.glb`, `grass-clumps/retarget.py` | The clip set; `retarget.py` moves clips between rigs bone by bone by rest-relative world rotation, scaling hip travel by hip height |
| VRM 1.0 humanoid rig, `VRMC_vrm` map, `socket_*` attachment bones | `character.py`, `twig-bb/CHARACTER-RIG.md` | The contract every figure here satisfies; `Humanoid` reads it |
| `bodyfit.py`, `realistic_bodies.py` | `grass-clumps/` | Finds joints on an arbitrary body mesh, turns an A-pose into the T-pose with volume-preserving skinning and rigs it to the VRM skeleton. Already done once, for Blender Studio's CC0 bodies |
| Garment painted by texel position | `character.py` `clothe()` | A suit described as rules over body-space position paints onto any body's texture |
| MakeHuman system assets (CC0) | `blender-asset-packs/*.zip` | See below |
| `Crowd`, `WanderingCrowd`, `Gait`, `ClipMap`, `Locomotion` | `OpenGLContext/character/` | 250 figures at 124 fps when they share rest-pose geometry |
| `add_level`, `opengl_decimate`, the `MSFT_lod` chain | engine, workspace | Level of detail on a skinned figure |
| `contentpacks` | `OpenGLContext/contentpacks/` | Where multi-hundred-megabyte data lives |
| `VRMC_vrm_animation` reader, BVH channels | `character/humanoid.py`, `character/hanim.py` | The clip-only format a captured motion can be written in |
| Blender 4.5.14 | `/usr/local/bin/blender` | Authoring and baking; MPFB is not installed |
| `openglcontext-towns` regional styles | `english`, `fantasy`, `german`, `breton`, `italian` | The styles a wardrobe and a population are keyed on; they name looks, not historical places |

**The MakeHuman pack in `blender-asset-packs/`** holds 517 files, all marked CC0 in
`packs/makehuman_system_assets.json` (the `.mhclo` headers say "explicitly released as CC0 in
september 2020"):

- 23 skin sets: young, middle-aged and old, African, Asian and Caucasian, female and male, plus extras;
- 10 hair styles (afro01, bob01, bob02, braid01, long01, ponytail01, short01 to short04) with 160
  colour-variant materials in the hair pack;
- eyes (high and low polygon, a set of iris materials), 12 eyebrows, 4 eyelashes, teeth, tongue;
- 20 clothing sets: modern suits, a fedora and six pairs of shoes, with colour variants;
- 7 proxy meshes: the 13,652-vertex base body (`hm08`), male and female bodies of 1,591 vertices, one of
  741 vertices, and a muscular one of each sex.

It contains no shape targets and no clothing from before 1900. Everything in it is bound to the `hm08`
base mesh: a garment's `.mhclo` ties each vertex to three base vertices with weights and an offset, so a
garment follows any body deformation of that mesh. The shape targets that deform the base mesh (age,
gender, weight, muscle, height, proportions, ancestry, and the face and body detail sets) come with
MPFB, the Blender add-on, and are not in these zips.

## Facts to confirm first (milestone M0)

The design assumes four things this container has not established:

1. (Settled by the spike: CC0, see *Spike results*.) The licence of the shape targets and the base mesh as shipped inside MPFB. MPFB's code is GPL-3.0
   (extensions.blender.org, github.com/makehumancommunity/mpfb2); its assets are described as CC0. The
   pack above says CC0 per file. M0 records the licence text that accompanies the target files.
2. The licence of the pose-estimation weights (MediaPipe Pose Landmarker, RTMPose and RTMW through
   MMPose). The code of both is Apache-2.0; Google's documentation states the docs are CC BY 4.0 and the
   samples Apache-2.0 and says nothing of the weights; a community conversion marks them Apache-2.0.
3. That skinned instance groups can vary per instance. `pbr.vert` already has a per-instance material
   index (`aInstanceMaterial`, location 10, "index into the material array"). Whether a skinned group uses
   it for a colour tint, and whether a `Crowd` accepts figures whose rest pose differs, is read from the
   code and measured in M0.
4. That a hundred separate skinned meshes cost what the plan assumes. `PER-OBJECT-FRAME-COST` measured
   about 15 microseconds of processor time per object per frame, which is 1.5 ms for 100 figures and
   30 ms at 2,000. M0 measures 100 unique figures against 100 instanced ones on this machine.

## Decisions this plan makes, for review

| # | Decision | Recommendation | Why |
|---|---|---|---|
| D1 | Where the generator lives | New repository `openglcontext-people` (NumPy, glTF out, no GL), beside `openglcontext-towns` and `opengl_extrusions`. The engine gets only the glue. | A game that wants random villagers at load time imports a component, not an editor. Matches how every other renderer-agnostic component is packaged |
| D2 | Where motion capture lives | New repository `opengl_motion`, separate from D1 | Different optional dependencies (an ONNX or MediaPipe runtime), different release cadence, useful without the generator |
| D3 | The shape space | The MakeHuman `hm08` base mesh and its targets, applied by our own NumPy code reading the CC0 data files | No GPL code is read or run at generation time, the whole path runs without Blender, one person takes milliseconds and the maths is unit-testable. Blender stays an authoring tool, as it is for `arsenal.py` |
| D4 | The visible body | The `hm08` body itself, rigged to the VRM skeleton with `bodyfit.py` and carrying the existing UAL clips. The Quaternius bodies remain available as a second body source if the M1 comparison says they are needed | Every MakeHuman asset (skins, hair, eyes, proxies, garments) is bound to `hm08`. A Quaternius body needs a wrap binding to `hm08`, and every garment's offsets were computed against the `hm08` surface, so they would intersect where the surfaces differ. Children and the old are real `hm08` targets, not a scaled adult. This departs from the brief's "start from the Quaternius models", and M1 produces the side-by-side that settles it |
| D5 | Unique versus shared geometry | One generator, two modes. Unique mode bakes any value. Crowd mode quantises build parameters to a lattice of shape classes so that people in one class share a mesh, and varies colour, hair, clothing and height per person | Instancing needs shared rest-pose geometry; a population wants 100 different people. Hero characters and the player's avatar use unique mode |
| D6 | Appearance variation | Skin tone, ancestry and facial shape are separate parameters. Defaults tie them together; any request can break the tie | A tone range wider than the 23 shipped skin textures, and a world whose peoples are invented, need continuous tone. Correlations are data, not rules |
| D7 | Is a person a node or a record | A plain frozen record with a JSON form and JSON Schema in `openglcontext_people`. The editor's pages are built from the schema by a new schema page builder in `ui/generate.py`. A scenegraph node wrapping the same fields, so X3D can carry a person, is added in the engine in M7 | The generator has no scenegraph dependency, and the schema carries the ranges, units and descriptions a page needs. The node rule in the workspace applies once the engine consumes a person at run time |
| D8 | Pose-estimation models | MediaPipe Pose Landmarker as the default backend, RTMW (through ONNX Runtime, no PyTorch) as the whole-body backend, both optional extras. SMPL-family models and AGPL detectors are excluded | Licence, dependency weight, and a body model whose licence forbids commercial use cannot be a dependency here |
| D9 | Clothing rules | Fantasy styling. No historical constraint and no gender constraint in any rule; garments expose cut parameters; commoners draw from a small garment set; named characters use an `Outfit` record | The audience expects the fantasy look of the period, and a crowd of commoners in two or three garment sets costs few draws |
| D10 | Non-human folk | Designed in, built after the human pipeline (M8). A `folk` weight vector, with each folk a data record over about 25 generic shape modifiers, parametric parts, palettes and tendencies. One biped skeleton for all. Tails and wings are deferred | Every clip, garment and crowd mechanism then works on every folk, mixed heritage is a blend, and a world author adds a folk without code. Body plans that change the skeleton are out of scope, and so are wings |
| D11 | The editor | A separate repository `openglcontext-people-editor`, an overlay-UI OpenGLContext application with no Qt, importing `openglcontext-editor`'s toolkit. Each milestone adds its panel to it, and a figure is reviewed in it | Matches `marble-editor` and `glisteel-editor`. Editors import the editor toolkit and shipped games do not. Building it from M1 makes it the review tool instead of a late addition |

## Layout

```
openglcontext-people/                NumPy only. Optional extras: none at run time.
  src/openglcontext_people/
    spec.py          PersonSpec, the vocabularies, validation, JSON Schema, describe()
    population.py    Population: quotas, conditional tendencies, affiliations, seeds
    tendencies.toml  the correlation tables, with sources
    shape/           targets.py (read .target), macros.py (age, gender, ...), space.py (apply)
    rig.py           joints from the shaped mesh, skin weights, the VRM skeleton, sockets
    skin.py          skin textures blended and aged, eye, wear, painted tight garments
    hair.py          styles from the kit, parametric hair cards, beards
    wardrobe.py      weighted garment tables: style x profession x wealth x age; Outfit records
    garments/        binding (.mhclo), fitting, layers, crests and tints
    parts.py         horns and tusks: parametric parts built with opengl_extrusions (M8)
    folk/            one TOML record per folk: modifiers, parts, palettes, tendencies (human first)
    classes.py       the shape-class lattice for crowd mode
    gltf.py          assemble one figure into GLB bytes, LODs included
    kit/             the content pack: targets, hair, garments, textures, provenance
  tests/
opengl_motion/                      NumPy. Optional extras: mediapipe, rtmw.
  src/opengl_motion/
    keypoints.py     the canonical keypoint set, PoseSource protocol, samples
    backends/        mediapipe.py, rtmw.py (each imports its runtime lazily)
    solve.py         joint positions to bone rotations on the VRM skeleton
    clean.py         smoothing, bone-length normalisation, foot contact, loop closure, key reduction
    clip.py          write VRMC_vrm_animation and glTF animation
    cli.py           oglc-motion
```

Engine side (`openglcontext/OpenGLContext/`):

- `character/people.py`: `people_crowd(figures, context)` builds a `WanderingCrowd` from generated figures,
  and `CharacterModel.from_person()` is a one-line wrapper over the generator when it is installed.
- Per-instance tint and material variation on skinned instance groups, and per-figure rest-pose
  variation in `Crowd` if M0 shows neither exists (see *Engine work*).
- `bin/people_demo.py`, the installed command `oglc-people`: the market square.
- `character/live.py`: a `LiveFigure` that changes a loaded figure's shape in place while it animates (see
  section 5).
- `ui/generate.py`: a page builder for a JSON-Schema record (labels, ranges, units and enumerations from
  the schema), beside the existing builder for node fields. The editor and any in-game customiser use it.

All three new repositories follow the workspace's New Projects list: `pyproject.toml` with ruff and mypy
configuration, GitHub CI with the suite and release on push to main when the version is not on PyPI,
added as submodules installed editable by `uv sync`, an entry in `tools/preflight.toml`, and entries in
the root `CLAUDE.md` project list. The editor repository is `openglcontext-people-editor`, package
`people_editor`, command `oglc-people-editor`, laid out like `marble-editor` and `glisteel-editor`.

## 1. Describing a person

### The dimensions

| Dimension | Type | Values and meaning |
|---|---|---|
| `folk` | weights over named folk | `human` now; `elf`, `dwarf`, `gnome`, `halfling`, `orc` and `tiefling` from M8. Weights sum to 1, so a half-elf will be `{human: .5, elf: .5}`. Sets the proportions, the parts it grows, the default palettes and the tendencies (see *Folk*) |
| `gender` | float 0 to 1 plus a label | 0 is the female extreme of the targets, 1 the male; labels `female`, `male`. The continuous value is the macro the targets use, so intermediate bodies exist |
| `age` | apparent years | child through old age, over the range the target set covers (read in M0). Named bands: `child`, `youth`, `adult`, `middle_aged`, `elderly`. The band reads the same on every folk; a folk's record may state its lifespan for the caller's use |
| `profession` | name | From a data table of about 30 to begin with (farmer, labourer, shepherd, miller, baker, butcher, smith, carpenter, mason, tanner, weaver, potter, fisher, hunter, innkeeper, servant, cook, merchant, scribe, cleric, healer, minstrel, beggar, guard, soldier, knight, noble, adventurer, mage). Professions carry no gender; adding one is a table row |
| `wealth` | 0 to 4, named `destitute`, `poor`, `modest`, `comfortable`, `wealthy` | Garment count, fabric, dye, trim, jewellery, cleanliness and mending. Capped by profession (a beggar is not wealthy unless asked) |
| `weight` | float 0 to 1, named `gaunt`, `lean`, `average`, `stout`, `heavy` | The weight macro |
| `muscle` | float 0 to 1 | The muscle macro; defaults from profession |
| `height` | float, metres, or `short`, `average`, `tall` | Within the range the folk, age and gender give (a halfling's `tall` is still under 1.3 m); height moves joints, so it is a shape input |
| `ancestry` | three weights (African, Asian, Caucasian) summing to 1 | The facial and body macro. A label for the engine, not for the world: a region maps it to its own peoples |
| `skin_tone` | float 0 to 1 on a measured ramp, with `undertone`; or a named colour | Independent of `ancestry`; defaults to the ancestry's centre. A folk's palette names other colours (green, grey, red, violet, blue) |
| `eye_colour` | `brown`, `hazel`, `green`, `blue`, `grey`, `amber`, and folk colours (`gold`, `violet`, `red`, `silver`) | The eye materials in the pack carry blue, bluegreen, brown and others; the rest are tints. A folk may set a pupil shape (round, slit, none) and an emissive glow strength |
| `hair_colour` | `black`, `dark_brown`, `brown`, `light_brown`, `blonde`, `red`, `grey`, `white`; fantasy colours (`silver`, `copper`, `green`, `blue`, `violet`, `pink`) | A melanin model (eumelanin, pheomelanin) per name, so tints are physical rather than arbitrary RGB; grey fraction rises with age |
| `hair_curl` | float 0 to 1, named `straight`, `wavy`, `curly`, `coily` | Drives the hair card generator and picks among kit styles |
| `hair_length` | float 0 to 1, or `bald`, `cropped`, `short`, `shoulder`, `long` | Same |
| `hair_style` | optional name | `bowl`, `braid`, `ponytail`, `tonsure`, `coif`, `afro`, and so on; chosen from profession, rank and fashion otherwise |
| `facial_hair` | optional name and length | Beards, moustaches; men only unless requested |
| `distinct` | float 0 to 1 | Spread of the face detail targets: how far from average this face is |
| `markings` | list of kit patterns with colour | Freckles, stripes, spots, scales, tattoos, scars, war paint; the decal layer a `crest` uses |
| `features` | per-part parameters | Ear length and point, horn count, length and curl, tusk size, set by the folk and overridable |
| `grime` | float 0 to 1 | Dirt and wear on skin and cloth. Follows the squalor setting `openglcontext-towns` already carries |

### Overrides

Overrides win over everything the sampler or the wardrobe chose, and apply to one person or a group:

- `hat`: a named item or `none`;
- `crest`: an emblem and its colours, painted on a stated garment region (surcoat chest, left breast,
  sleeve, back) and on a shield if one is held;
- `accent`: a colour for the trim slots (hat band, sash, collar, hem, tabard field);
- `outfit`: a whole named outfit, an `Outfit` record built piece by piece (see *Custom outfits*), or
  `slots` to replace single garments;
- `affiliation`: a named group (guild, house, watch, order) that supplies default `crest`, `accent`,
  headgear and an outfit tint, so "the city watch" is one record and thirty people wear it.

### Population

`Population(count, seed, region, rank, ...)` returns `PersonSpec`s.

- Quotas are exact. A marginal such as `hair_colour={'blonde': .10, 'brown': .20, 'red': .02,
  'black': 'rest'}` is turned into integer counts by the largest-remainder method (10, 20, 2, 68 of 100)
  and the labels are placed by a seeded permutation. A marginal without quotas (such as age) is sampled
  from its distribution.
- The constrained attribute is placed first. Attributes that depend on it are then drawn conditionally.
  Skin tone, ancestry and curl are drawn from tables conditioned on hair colour and region, so the red
  heads curl 95% of the time and the people with dark skin mostly have curly or coily hair, as the brief
  asks. The tables are in `tendencies.toml` with a source for each row; the two values the brief gives are
  the first rows, and the rest are filled from published population statistics in M2 and reviewed.
- Tendencies are probabilities, never rules. Any combination can be requested, for one person or for the
  whole population, and a request's explicit values outrank a table.
- Region sets the starting distributions: names the five `openglcontext-towns` styles, each with its own mix of
  ancestry weights, hair colours, tones and fashions, as data a world author can replace.
- Folk are a quota like any other: `folk={'human': .70, 'elf': .10, 'dwarf': .10, 'halfling': .05,
  'orc': .05}` gives exact counts. Palettes and tendencies are then drawn from each person's folk. An
  explicit request always wins over a palette: a blue-haired human is allowed, and a folk's palette only
  sets the default and its odds.
- Each person has a random stream of its own, spawned from the seed and the person's index, so changing
  the count or one quota changes the labels it governs and nothing else about anyone.
- Fixed people mix with sampled ones: `fixed=[PersonSpec(...), ...]` holds those places, and
  `affiliations={'city_watch': 8}` takes eight of the sampled people into a group.
- Professions follow the region and rank: a commoner population draws professions from a weighted table,
  and wealth is drawn given profession. A request may fix either.

### The LLM interface

The engine ships no LLM client. It ships what makes a model's output usable:

- `openglcontext_people.schema()` returns the JSON Schema for a `PopulationRequest` and a `PersonSpec`;
- `openglcontext_people.describe()` returns the vocabulary as text for a system prompt: every enumerated value
  with a one-line meaning, every numeric field with its unit and range, and two worked requests;
- `validate(data)` returns every error at once, each with the path, the value given and the values
  allowed, and for a misspelt name the closest allowed one, so a caller can pass the list back to the
  model for a repair. It uses the engine's `documentvalues` conventions (a value is checked, defaulted or
  reported, and a part the document cannot be read without raises `DocumentError`).
- Nothing from a model reaches a file path, a command or code: the request is data, resolved against the
  kit by name.

`docs/people.rst` shows the Claude API call with the schema as a tool input, a validate-and-repair loop,
and the example "a hundred commoners" request. A player customising their own avatar uses the same
`PersonSpec`: the same fields, a page of sliders and menus generated from them (M7), and a rebuild of one
figure.

## 2. Making the figure

### Shape: targets applied in NumPy (D3)

A MakeHuman target is a text file of vertex indices and displacement vectors. The macro modifiers
(gender, age, weight, muscle, height, proportions, ancestry) blend a set of corner targets by
multilinear weights, and detail modifiers (face, torso, limbs, hands and feet) add single targets.
`shape/` does this in NumPy:

- `targets.py` reads a `.target` file into sparse index and delta arrays;
- `macros.py` turns macro values into weights over the corner targets. The scheme is read off the target
  names in the CC0 data and the published MakeHuman user documentation, and checked with a test: at every
  corner of the macro cube the blended result equals that corner's target, and the weights sum to 1 along
  each axis. If a fact cannot be had from data or documentation, the CLEAN-ROOM procedure below applies;
- `space.py` applies a `PersonSpec` to the base mesh: macros first, then the face and body detail targets
  drawn from `distinct` and the person's random stream.

Cost target: under 10 ms for a body at full resolution, so a hundred people shape in about a second.

### Folk: elves, dwarves and the rest

This subsection is the design for M8. Before then the only folk is `human`, `folk/human.toml` is the
record of the shipped defaults, and the generic shape modifiers exist because `distinct` draws on them.

A `Folk` is a record in `folk/<name>.toml`. Adding one is a file, plus any parts or targets it needs that
the kit lacks. It holds:

- a vector over the generic shape modifiers below, a height range in metres, build ranges, and an
  apparent-age mapping;
- the parts it grows (horns, tusks) with a parameter range for each;
- palettes for skin, hair and eyes, as named ranges with odds, in the fantasy colours as well as the
  human ones;
- tendencies for the sampler: hair styles, beards, professions, wardrobe style weights;
- the clearance its parts need from garments.

**Shape.** Folk differ by proportion and by feature, and both are shape modifiers on `hm08`. The plan
defines about 25 generic, signed modifiers, each a weight over one or more targets: overall height, head
size, arm length, leg length, torso length, shoulder width, hand size, foot size, neck length, belly, ear
length, ear point, ear angle, brow ridge, cheekbone, jaw width, chin, nose size and bridge, eye size and
spacing, mouth width, and lower-canine jaw for tusks. MakeHuman's detail targets already cover many of
these (M0 inventories them); the rest are sculpted in Blender on `hm08` as original work in the same
`.target` format and released CC0 with the kit. A folk is a preset over them. A dwarf is a short-limbed,
wide-shouldered, long-torsoed, big-handed figure with a heavy brow; a gnome and a halfling are small adults
with a few child-face features; an elf is tall and long-limbed with long pointed ears and high
cheekbones; an orc is big, heavy-muscled, long-armed and underslung-jawed. The values are set by eye on
character sheets in M8. The modifiers are also what `distinct` draws on for humans, so a human face and a
folk face share one mechanism.

Modifiers go beyond the range the human targets were authored for, and a linear sum of targets develops
artifacts at the extremes. Folk presets that need more than the shipped range get their own corrective
targets, and a test bounds the artifact: no triangle flips, no edge stretches beyond a limit, no
self-intersection of limb and torso.

**Mixed heritage** is the weight vector. Modifiers blend linearly, a part's size scales with its folk's
weight and appears above a threshold, and palettes draw from each folk in proportion. A request for a
half-orc and a request for a human with a small tusk are both expressed.

**Parts** (`parts.py`) are meshes built from parameters with `opengl_extrusions`' tubing: a path, a
radius profile, a taper and a curl. Horns run from straight to a ram's curl, with a count and a spread;
tusks are short horns on the jaw. Each part names its attachment (a bone and an anchor in head space), a
material (horn, bone, scale) with a tint, and a keep-out volume. Ears are shape, not parts. Parts attach
rigidly to the head. Tails are deferred: a tail would be a chain of extra bones under the hips that no clip
animates, with its own driver and a port in hip and leg garments, and none of that is built or reserved
beyond the skeleton allowing extra bones.

**Colour.** A palette entry is a colour range, not a texture. For skin, the baker keeps the detail
(lightness, pores, veins) of the blended human skin textures and takes hue and chroma from the palette, so
a green orc and a violet tiefling keep skin detail rather than a flat colour. The human `skin_tone` ramp
stays for the human tones. Markings use the decal layer. Eyes take an iris colour, a pupil shape and an
emissive strength the engine's emissive channel draws.

**Animation.** Every folk keeps the VRM skeleton with extra bones, so every clip plays. Different limb
lengths need nothing new: retargeting carries rotations, root motion scales with hip height, and `Gait`
scales the clip clock by the body's speed against its stride, so a short-legged dwarf takes more steps for
the same ground. A test walks and runs each folk's extreme body through `gaitmeasure` and bounds foot
skating. Clips acted out on camera (section 4) are solved on the canonical skeleton and play on every
folk the same way.

**Clothing.** Garments bind to `hm08`, so they follow the proportion modifiers. Ears, horns, tusks
and beards break garments authored for a human head, so each part publishes its keep-out volume in
its bone's frame. Headgear carries clearance variants: a hood or helm has a parametric ear and horn
opening or bulge. Hair is trimmed by the same volumes. A fit test runs every headgear garment against
every folk's parts at their parameter extremes.

**Crowds.** Folk is an axis of the shape-class lattice. A world of seven folk needs on the order of 100 to
200 classes where one human folk needs 30 to 60, and the generator reports the count so a world author can
trade variety against draws. Height inside a class band is per-instance scale. Parts are separate meshes
and share by type and parameter bucket.

**Scope.** Every folk is a biped on the humanoid skeleton. Digitigrade legs (which change the leg IK and the
retarget), centaurs, wings and non-humanoid body plans are outside this plan. Folk designs are original to the kit. The folk names are labels in data, and no
published setting's art or designs are used.

### Rig and skin weights

The base mesh has one topology, so skin weights are made once, in Blender, by running `bodyfit.py` and
`realistic_bodies.py`'s volume-preserving skinning on the reference body. Each person then needs only
the joint positions: each joint is a fixed weighted average of base vertices, found in the same one-time
step, so after the shape is applied the joints move with the body and the inverse bind matrices follow.
The skeleton is the VRM humanoid under a `root`, with the `socket_grip`, `socket_offhand`, `socket_back`
and `socket_view` bones, the T-pose rest and the `VRMC_vrm` map that `character.py` writes already. No
Blender runs per person.

Because the rest pose is a T-pose with VRM names, the existing UAL clips play through `retarget.py`'s
rest-relative method, and hip travel scales with each person's hip height, so strides stay matched to
leg length. `Locomotion.fit_to_height` and `measure_stride` take care of ground speed.

### Head, eyes, skin

- Skin: the 23 shipped skin textures are blended by ancestry weights and age band, shifted along the
  tone ramp and the undertone, with a wear layer (grime, ruddiness, sun, age spots, scars from a small kit)
  baked into one body atlas. Hand-authored extras are not required for tone coverage.
- Eyes: the pack's eye meshes, with iris colour from the materials or a tint.
- Eyebrows, lashes, teeth, tongue: from the pack, with eyebrow colour following hair colour.
- Faces vary through the detail targets, so the same macros do not give the same face.

### Hair

The pack has 10 styles and only `afro01` is curly. Curl and length are continuous in the description, so:

- kit styles carry the colour as a tint on a neutral texture instead of 160 colour-named materials;
- a parametric hair card generator (`hair.py`) builds styles the kit lacks: strands grouped into ribbon
  cards with length, curl amplitude and frequency, parting and volume as inputs, textured from a shared
  strand atlas, weighted rigidly to the head bone. Fantasy-medieval styles (bowl cut, braids, ponytails, topknots, shaved sides, coifs under hats) are
  parameter presets;
- beards and moustaches use the same card generator on the jaw;
- hair colour is a physical model (see the dimensions table), greyed by age, and the tint is applied at
  draw time in crowd mode and baked in unique mode.

### Clothing: fantasy medieval

The pack's garments are modern and cover only a few slots, so the wardrobe is authored here and is the
long item in the plan. It targets the fantasy-medieval look audiences expect: tunics, kirtles, bodices,
skirts, trousers, capes, hoods, corsets, bracers, pauldrons and plate, in any cut. Historical accuracy is
not a requirement and nothing is rejected for lacking it.

Four consequences for the design:

- No garment is tied to a gender. Every garment binds to the `hm08` base mesh, whose gender macro is
  continuous, so each one fits every value of it. A garment's silhouette features (a sculpted cuirass, a
  waist cut, a bodice) are parameters with a neutral default, not properties of a female or male version.
  A test fits every garment to the corners of the gender, weight and muscle macros.
- Cut is a parameter. A garment exposes the dimensions that make it revealing or covering: sleeve length
  (0 for sleeveless, to the wrist), neckline depth and width, back cut, midriff, hem height, leg
  coverage. Bare arms and a plunging neckline are a parameter value. The wardrobe table sets defaults
  and ranges per profession and wealth.
- Every body keeps a base layer (smallclothes, painted and, where it helps, a thin shell) that sits under
  the garments, so a cut-away always shows skin or underlayer and never the open end of a mesh. Its
  coverage is a setting of the population or the person, with a default.
- Skin must look right where a covering wardrobe would hide it: arms, shoulders, chest, midriff and legs
  are visible by design, so the skin atlas, the body detail targets and the normal map are checked there
  at close range (M3).

**How a garment fits.** Each garment is authored once against the unmodified `hm08` body and carries an
`.mhclo`-style binding: each vertex ties to three base vertices with weights and an offset. For any
shaped body the garment's positions are recomputed from the binding, so a tunic follows `weight`, `age`
and `height` with no per-person work beyond a gather. Garments are layered (under, body, over, outer),
and each layer is pushed outward by a margin so layers do not intersect. At extreme `weight` and `muscle`,
a per-garment ease parameter and a final pass that moves any vertex found inside the layer below back out
along its normal keep the layers apart.

**Three kinds of garment**, cheapest first:

1. Painted, no geometry: hose, a close-fitting kirtle bodice, sleeves to the wrist, gloves, boots' colour,
   undershirt at the neck, trim bands. `character.py` `clothe()` already paints a suit by asking where a
   texel lands on the body; the same rule set, extended with region masks, paints these.
2. Shell, derived: tunics, gowns, skirts, hoods, cloaks, aprons, tabards. Made from the body's own
   region masks, offset outward, then flared or draped by a few parameters (hem length, flare, fullness).
   These are authored as parametric shells in Blender scripts (`arsenal.py` is the pattern), exported
   as garment records, and drawn from the same record for every person.
3. Kit pieces, authored once: hats (cap, coif, hood, straw hat, felt hat, circlet, helm), belts and
   pouches, boots, armour (gambeson, mail shirt, brigandine, plate pieces, surcoat), jewellery. Rigid
   ones are attached to the head or a socket bone and skinned pieces use the body's weights.

CC0 fantasy and medieval sources are surveyed first, with the licence of each recorded; anything not CC0
is rejected for the shipped kit.

**The wardrobe** (`wardrobe.py`) is a table, not code. For a style, a profession, a wealth tier and an age
band it lists candidate garments per layer with a weight each, their colour roles and fabrics, and the
props a profession carries (a smith's apron and hammer socket, a shepherd's crook and hat, a scribe's
satchel). Gender is an optional multiplier on a weight and can never set one to zero, so a lint test
fails any table row that excludes a garment by gender. A world that wants stricter conventions edits its
weights.

The default commoner is two or three garment sets: a long-sleeved dress or tunic over a skirt or
trousers, with a few colour roles. A population of 100 commoners then needs few distinct meshes, which is
what keeps the crowd draw count low. Wealth drives:

- layer count and cut: a single layer for `destitute`; under-layer, over-layer, belt and hood for
  `modest`; mantle, trim and jewellery for `wealthy`;
- dye: undyed linen and wool in the lower tiers, saturated dyes higher up, as tint ranges per tier. A
  world can switch on a sumptuary rule that reserves colours by rank; the default does not;
- fabric: roughness, a sheen term for silk, a weave normal map;
- wear: patches, mending, hem dirt, scaling with `grime` and inversely with wealth.

### Custom outfits

A player character or a named NPC is dressed by an `Outfit` record, not the wardrobe table:

- a list of slotted pieces (head, face, neck, shoulders, torso under, torso over, arms, hands, waist,
  hips, legs, feet, back, held), each a garment from the kit with its cut parameters, a material choice
  (cloth, leather, mail, plate, fur, with a colour and a trim colour for each) and optional decals;
- a name, a licence and a version, stored as JSON beside the person, so outfits are shareable;
- full armour is a set of pieces in the same slots: a breastplate with pauldrons and greaves on any body, in
  any combination with bare limbs or cloth;
- partial overrides compose with a wardrobe pick: `outfit.replace('legs', ...)` on a sampled commoner.

Unique mode bakes a custom outfit into its own atlas. The editor's Outfit panel edits one live,
and the slow part of a rebuild is a background task (`loaders/background.py`). An LLM can fill in an `Outfit`
against the same schema as a `PersonSpec`: "a barefoot ranger in a short green cape, leather bracers, and a
sleeveless jerkin" is slots, cut parameters and colours.

**Affiliations and overrides** are applied last: an `accent` replaces the trim slots' colour, a `crest`
is rendered into the atlas as a decal at a named anchor in a garment's UV space (an emblem image or a
procedural device: field, ordinary, tinctures), and `hat` replaces the headgear slot. Hair that would
poke through a hat is trimmed by a per-hat mask on the hair cards.

## 3. Crowd mode and the engine

### Shape classes (D5)

`classes.py` defines a lattice over the parameters that change the rest-pose mesh: gender band, age band,
weight band, muscle band, plus a height scale handled in the skeleton. About 30 to 60 classes cover a
population. Each person is assigned the nearest class and keeps a per-person uniform scale (height) and
a mild non-uniform scale on the limbs if `Crowd` can pose it (M0). People in one class share the body mesh,
the hair mesh when they share a style, and a hat mesh when they share a hat. Variety comes from:

- tints for skin undertone, hair, eyes, and garment colours, as per-instance values;
- the choice among garment sets, hats, hair styles and props;
- height scale;
- the face detail targets, which are folded into a small set of face variants per class;
- clips with per-person rate and phase (`WanderingCrowd` already varies them).

The number of draws becomes the number of distinct (class, hair, outfit) combinations a population
uses, which the generator reports so a world author can trade variety against draw count.

### Level of detail

| Level | What it is | Triangles for the whole figure |
|---|---|---|
| high | body, eyes, hair and clothes, each reduced with `opengl_decimate` to its share | 10,000 at most |
| medium | the same, reduced further; laces and other made geometry are dropped | 1,000 at most |
| below medium | a proxy mesh with hair and clothing merged into the body's draw (`proxymeshes/male1591` and `proxy741` in the pack), then an octahedral impostor | to be measured in M5 |

The budgets are totals for everything drawn, set by review on 2026-11-08: a high-detail figure is no more than about
10,000 triangles and a medium one about 1,000. The shares go by surface area times what a square metre of that kind
of part is worth (skin 8, hair 4, clothing 1), so the face and hands keep their detail while a coat gives it up.
Reducing below medium by decimation tears the surface (holes at the neck, torn trousers at 300 triangles), so the
levels under it are a different kind of mesh.

Hair, clothing and eyes are merged into the body's draw at levels 2 and 3. The levels are added with
`model.add_level()`, which already keeps one skeleton over all of them. The numbers are targets that M5
measures against the crowd harness (`tests/helpers/_crowd_perf_harness.py`).

### Textures

One person at 1,024 pixels square is 5.6 MB uncompressed with mips, so 100 uniquely textured people are
about 560 MB. Unique mode compresses and crowd mode shares:

- crowd mode uses per-class atlases at 512 and a neutral albedo that tints take, so memory scales with
  the number of classes, not people;
- GPU-compressed output (BC7, ASTC, ETC2) goes in KTX 2 with `KHR_texture_basisu`. `opengl_basisu` decodes
  these; an encoder is a separate tool (the basis_universal command-line encoder, Apache-2.0) and is
  listed as a build-time dependency of the content pack;
- budgets per person at level 0 are an output of M5, not an input.

### Engine work, only where M0 shows a gap

- Per-instance colour or material index on skinned instance groups (`pbr.vert` has the index; the skinned
  path and the shadow depth pass must agree on it, as the crowd shadow fix required).
- `Crowd` posing figures whose rest-pose joint offsets differ, or at least a per-figure scale on the
  skeleton, so people of different height share clips. If the GPU skeleton pass assumes one rest pose per
  build, the build key becomes the shape class and height is per-instance scale on the model matrix, with
  stride matched through `Gait`.
- A check for `check_still_frame`, `check_scaling` and `check_mirrored_render` on the new draw paths,
  per `CLAUDE.md`'s defect-class list.

## 4. Motion from video

### What the pipeline does

```
video  ->  per-frame keypoints  ->  clean  ->  solve  ->  clean  ->  clip
           (backend, 2D + 3D)      (filter,    (bone      (foot     (VRMC_vrm_animation,
                                    bone-       rotations  contact,  glTF animation)
                                    length)     on VRM)    loop)
```

`oglc-motion capture video.mp4 --name shrug --out shrug.vrma [--loop] [--trim 1.2:3.8] [--mirror]
[--root-motion in-place|travel]` writes a clip on the canonical VRM skeleton, and `oglc-motion preview`
plays it on a figure in a window. Any avatar plays it through the same rest-relative retarget the UAL
clips use, so one acted clip serves every person, and a `ClipMap` role (`wave`, `shrug`, `work_hammer`)
names it.

### Backends

| Backend | Gives | Licence status | Notes |
|---|---|---|---|
| MediaPipe Pose Landmarker (BlazePose GHUM) | 33 landmarks, 2D and 3D "world" coordinates in metres with the origin at the hips; includes heel, foot index and hand points | Apache-2.0 code; weights to confirm in M0 | Default. One person, CPU real time, `pip install` |
| RTMW through ONNX Runtime | Whole-body 133 keypoints with 3D variants (body, hands, face) | Apache-2.0 code in MMPose; weights to confirm | For hands and faces and several people. No PyTorch; the ONNX export is used directly |
| SMPL-family models (HMR2.0, WHAM, TRAM) | Body model fits | Non-commercial body model licence | Excluded |
| AGPL detectors (Ultralytics YOLO) | Person boxes | AGPL | Excluded; RTMDet is the detector with RTMW |

A `PoseSource` protocol returns, per frame, joint positions in a canonical keypoint set, a confidence per
joint and a timestamp. Backends import their runtime when constructed, so the package installs and tests
without either. Adding a backend is one file.

### Solving, and what does not come from keypoints

Joint positions give bone directions. They do not give twist about the bone, and monocular depth is
noisy. The solver:

- normalises bone lengths per frame to the canonical skeleton (the landmarks' limb lengths vary
  frame to frame);
- sets each bone's rotation to turn its rest direction onto the observed direction, parent first;
- recovers twist from the extra keypoints (the pinky and index points give the forearm twist, heel and
  foot-index give the foot's roll and yaw, the shoulders and hips give the spine's), and otherwise from
  an anatomical default blended towards the previous frame;
- applies joint limits from `character/hanim.py`'s limits table;
- smooths with a One Euro filter (speed-adaptive) on positions, then a quaternion filter on rotations;
- detects foot contact from the foot's height and speed, pins the planted foot with two-bone IK (the
  engine's `solve_reach` method in `character.py`), and reconstructs root motion from the hips with the
  skating removed; in-place output drops it for locomotion clips;
- closes a cycle: for `--loop`, finds the best loop point, crossfades the ends, and reports the residual;
- reduces keys with a rotation-error tolerance, so a 30 fps clip of 3 seconds stores about a third of the
  keys.

Face and fingers are optional: with RTMW's hand points, finger curls map to the VRM digit bones for
gestures; without, hands keep an idle shape.

### How it is tested without a video

The ground truth is the engine's own: take a UAL clip, run forward kinematics on the VRM skeleton to get
joint positions, add noise of a stated size and depth error, run the solver, and compare angles with the
original clip. This runs in CI with no model, no camera and no media file, and sets the accuracy the
solver is held to (mean joint angle error in degrees per bone group, foot-skating distance in metres).
Backends are tested with a short CC0 or self-recorded clip stored in the repository with its provenance,
skipped where the runtime is absent. `oglc-gait` and `oglc-character-sheet` check the finished clip's
stride and foot landings by eye and by number.

## 5. The editor: `oglc-people-editor`

An OpenGLContext application on the engine's overlay UI (`ui/`), in a repository of its own like
`marble-editor`. The window has a viewport in the middle, tabbed settings panels on the left and an
animation dock along the bottom. Every control changes the figure on screen while its animation keeps
playing.

### Panels

The settings panels are built from the `PersonSpec` and `Outfit` schemas, so a new dimension appears with no
UI work.

| Panel | Controls |
|---|---|
| Person | Folk weights (normalised to sum to 1), gender, apparent age, height, weight, muscle, ancestry weights, `distinct`, seed with a reroll button |
| Face | The generic shape modifiers (ears, brow, jaw, nose, eyes), eye colour, pupil shape, glow, parts (horn count, length and curl; tusks) |
| Hair | Style, length, curl, colour, grey fraction, facial hair |
| Skin | Tone ramp or palette colour, undertone, markings, grime |
| Outfit | A row per slot: garment, cut parameters (sleeve, neckline, midriff, hem), material, colour, trim, decals. A button draws a wardrobe pick from profession and wealth. Affiliation, crest, accent and hat overrides |
| Population | A request box taking JSON; a sheet of the sampled people; click one to edit it; lock chosen attributes and reroll the rest; make variations of one person; realised counts beside the requested quotas |
| Capture | A video file, a backend, a progress bar on the background pool, a preview of the result on the figure, trim, loop, mirror and in-place options, save to the clip library |
| Export | GLB for a unique figure or a shape class, `.person.json`, `.population.json`, a character sheet image |

Every panel has undo and redo. A drag is one undo step.

### Viewport

- Orbit, dolly and pan from the toolkit's `orbitview`; front, side, back and three-quarter views at once
  through the engine's multi-view layouts; a turntable.
- Lighting presets: a neutral studio, daylight with a sky, and a tavern with firelight.
- A 1.8 m ruler and a ground grid, so a halfling beside an orc reads in metres.
- Level of detail from 0 to the impostor, with triangle, draw and texture-memory figures in the HUD overlay,
  so the cost of a choice is visible as it is made.
- Overlays: skeleton, joint limits, folk keep-out volumes, garment layers, wireframe.
- A second figure beside the first for comparison: two specs, or one spec under two folk.

### Animation, in the same window

- The clip list shows the model's roles (`idle`, `walk`, `run`, `jump`, `die`, the weapon stances) and
  the clip library, acted clips included. Controls: play, pause, scrub, speed, loop.
- Layers: a base clip with a second clip masked to the upper body (a wave while walking), through
  `model.layer` and `model.mask`.
- A treadmill for locomotion: a speed slider drives `Locomotion` and `Gait`, the ground scrolls under the
  figure, foot-contact markers show on the feet, and `gaitmeasure`'s skating figure is printed. A short-legged
  dwarf and a long-legged elf are judged here, by number.
- Props: the profession's held items on the sockets (`socket_grip`, `socket_offhand`, `socket_back`).
- Playback continues through a slider change. Dragging the height slider while a walk plays shows the stride
  change.

### Live updates

A slider moves at the speed of the work it causes. A plain `RebuildPlanner` (no GL) takes the changed
fields and the frame budget and returns which tiers to run:

| Tier | Work | Runs | Target |
|---|---|---|---|
| 0 | Colours, tints, emissive strength, marking strength: uniforms | The same frame | Nothing rebuilt |
| 1 | Shape: modifiers to vertices, joints and inverse bind matrices; garments rebound; parts placed | Every frame of a drag, on the render thread | 16 ms at level 0 |
| 2 | Regenerated parts and hair cards | 100 ms after the last change | 100 ms |
| 3 | Texture atlas bake: a 256-pixel preview first, then 1,024 | On a worker in the background pool; the full bake after 300 ms idle | Preview in 150 ms |

Each request carries a generation number. A worker result for an older generation is dropped, so a slow
bake never replaces a newer one.

The engine change this needs is `LiveFigure` (`character/live.py`): the rest geometry of a loaded
`CharacterModel` replaced in place, with its animation untouched.

- Position, normal and tangent buffers are rewritten with sub-data, and the rig's rest transforms, the
  inverse bind matrices and the GPU skeleton's rest data are rewritten with them. Clips carry only
  rotations and hip translation, so they keep playing.
- Everything derived from the old shape is invalidated: the skeleton arrays, bounding volumes, shadow-caster
  bounds, socket positions, a ragdoll rig's spec, `fit_to_height` and the measured stride. Each is covered by
  `check_memo_inputs` with one edit per input.
- A change that alters the triangle count (a different garment, a hair style) swaps in a new model and carries
  the animation clock and the playing clips across.

### Structure

- `EditorSession` (no GL): the spec and outfit, the undo stack with drag coalescing, the dirty tiers, the
  selection, the clip state, saving and loading. The panels read it and call it, and hold no logic, so the
  logic is tested without a window.
- Files: `.person.json` holds the spec, the outfit, the seed and the kit version, so the same file builds
  the same person later. `.population.json` holds a request. The demos load both.
- In-game customising: a game's own customiser is a small panel from the same schema page builder driving a
  `LiveFigure`, built in the engine and not importing the editor.

## Licensing and clean room

- Data under CC0 (the system assets, targets and base mesh, subject to M0 item 1) is used directly, with
  `kit/provenance.json` recording source, licence and the licence text for every file shipped.
- MPFB's Python code is GPL-3.0 and is not copied, translated or read for structure. The generator does
  not import it. It may be installed in a scratch Blender to extract the target data files, as a user would.
- The macro-combination scheme and the target file format are taken from the data and the published
  documentation. If a fact is needed that only the MakeHuman or MPFB source states, the CLEAN-ROOM.md
  procedure applies: a Reader sub-agent reads the source and writes a facts-only specification into
  `openglcontext/specs/` (the directory beside `gaussian-splats.md`), the Implementer sees only the spec,
  and the code cites the spec.
- Pose models are optional extras installed by the user; no model weights are shipped in the wheels. Weights
  licences are recorded in `docs/` and checked by a test that reads the pinned model hashes.
- Kit pieces from third parties are CC0 only, each with a provenance entry.
- Content delivery: the kit is a content pack (`contentpacks`, `release-assets.py`), downloaded on first
  use, since the targets and textures run to hundreds of megabytes.

## Budgets and the tests that hold them

| Quantity | Target | Test |
|---|---|---|
| Quota exactness | counts equal the integer quotas for every count from 1 to 500 | property test on largest-remainder |
| Conditional tendencies | observed rate within a binomial interval of the table over 10,000 samples | statistical test with a fixed seed |
| Determinism | same request, same bytes | hash test; also one person stable when the count changes |
| Macro corners | blended result equals the corner target exactly | unit test against the data |
| Figure loads | every sampled figure loads as a `CharacterModel`, `Humanoid` resolves, 23+ UAL clips map | test over 100 sampled people |
| Fit | no garment vertex inside the layer below by more than 1 mm over the corner bodies | geometric test at the extremes of weight, muscle, age, gender |
| No gender exclusions | every garment fits the corners of the gender macro; no wardrobe row weights a garment to zero by gender | fit test, and a lint test over the tables |
| Cut parameters | sleeve, neckline, midriff and hem extremes produce closed meshes over the base layer, with no hole to the body's interior | geometric test over the parameter corners |
| Folk shape | every folk preset at the corners of its height and build ranges has no flipped triangle, no edge stretched beyond a stated limit and no limb-torso intersection | geometric test over the presets |
| Folk fit | every headgear garment clears every folk's parts at their extremes | fit test |
| Folk gait | foot skating under a stated bound for walk and run on each folk's extreme body | `gaitmeasure` test |
| Folk quotas | folk counts equal the integer quotas; an explicit palette override always applies | property test |
| Slider latency | a shape drag at level 0 is within 16 ms of render-thread work per frame on the reference machine, and the animation clock does not stall | `serial` timing test through `RebuildPlanner` and `LiveFigure` |
| Stale work | a bake result for an older generation never replaces a newer one; a drag is one undo step | unit tests on the session and planner |
| Live figure | after a shape change a playing clip continues without a pop; every derived cache changes | `check_memo_inputs`, pose-continuity test |
| Editor | the application opens, shows each panel, and plays a clip while a slider moves | script test in the editor project, screenshot per panel |
| Custom outfit | an `Outfit` round-trips through JSON; a full plate set and a nearly bare set both build on every body corner | unit test and character sheet |
| Height | within 2 cm of the request | test |
| Triangles | per level within the table above | test |
| Generation time | under 50 ms a person at level 0 excluding textures; 100 people in under 10 s | `serial` timing test |
| Draws | a 100-person crowd draws in at most the number of distinct combinations plus 6 | `check_scaling` and the crowd harness |
| Still frame | a still crowd's second frame makes, fills and compiles nothing | `check_still_frame` |
| Solver accuracy | held to the round-trip numbers recorded in M6a | synthetic round trip |
| Visual | a character sheet of 24 people, in `tests/reference_images/` | visual regression |

Every milestone is red/green: the test exists and fails before the code. Logic that would live in a
window-bound class (the customiser page, the preview window) is a plain object taking its inputs, with a
thin shell around it.

## Documentation and demo

- New `docs/people.rst`: the description, the population request, the LLM workflow, unique and crowd modes,
  the kit and its licences, the budgets. New `docs/motion.rst` (or a section of `docs/characters.rst`):
  `oglc-motion`, the backends, the accuracy figures.
- `docs/characters.rst`: a section on populations beside "A crowd that walks about".
- `docs/structure.rst`, the directory map in `openglcontext/CLAUDE.md`, and `plans/PROJECT-PLAN.md` (a row
  for this plan, added with this commit).
- Root `CLAUDE.md`: entries for `openglcontext_people`, `opengl_motion` and `openglcontext-people-editor` when the repositories exist.
- The editor's README, a chapter "Editing a person" in `docs/people.rst`, and panel screenshots made by the
  documentation-images tool from the running application.
- The demo `oglc-people` is an installed command: a market square of 100 commoners with the brief's hair
  mix, a guard patrol in a shared livery, a few hero figures in unique mode, and a customiser panel
  for the player's own avatar built from the schema page builder. It uses the cloth and metal materials the engine's other demos
  use, with garment textures from the kit.
- A second demo clip in the repository, acted out and captured by `oglc-motion`, shown on three
  different people.

## Milestones

Sizes are relative: S a few days, M about a week, L two weeks or more.

| M | What | Size | Gate |
|---|---|---|---|
| M0 | Confirm the four facts. Fetch the target set; record licence text. Read the `.target` and `.mhclo` formats from files. List which MakeHuman detail targets already give ears, nose, brow, jaw, eyes and limb proportions. Read the engine for per-instance variation and rest-pose variation. Measure 100 unique against 100 instanced figures. Fetch the pose models and record weights licences | S | Go or stop on licences; D5's lattice size from the measurement |
| M1 | `openglcontext-people` repository, `LiveFigure`, and the first version of `oglc-people-editor` with shape sliders and the animation dock. `shape/`; macros tested at corners; reference body rigged once in Blender; `gltf.py` writes one figure; it loads, plays a UAL clip, appears on a character sheet. A Quaternius body bound to `hm08` for the comparison | L | G1: D4 decided from the side-by-side sheets and the cost of the binding |
| M2 | `spec.py`, `population.py`, `tendencies.toml`, schema, `describe()`, `validate()`. A population of bare bodies with the correct quotas. A Claude API example in the docs | M | Distribution tests pass; a model fills in the schema from the sentence in the brief |
| M3 | Skin, eyes, eyebrows, grime; hair kit and the hair card generator; beards; ageing and greying | L | A sheet of 24 faces and heads in varied colouring |
| M4 | Garment binding; fit pass; painted layer; shells; first kit of about 12 pieces; the wardrobe tables for the `fantasy` and `english` styles; the `Outfit` record and its schema; wealth and professions; affiliation, accent, crest, hat overrides | L, then more for the other regions | Sheets of every profession at every wealth; fit test at extremes |
| M5 | Shape classes; LODs; per-instance tint and any `Crowd` change; `people_crowd`; budgets; `oglc-people` with 100 commoners | L | Crowd harness numbers; draw count; still-frame and scaling checks |
| M6a | `opengl_motion` repository; keypoint set; solver; cleaner; clip writer; synthetic round trip | M | Accuracy numbers recorded |
| M6b | MediaPipe backend; RTMW backend; `oglc-motion capture` and `preview`; the acted demo clip | M | A phone video of a person becomes a clip that plays on three avatars with no foot skating over 2 cm |
| M7 | X3D carrying a person (the node wrapper); the schema page builder in `ui/generate.py` for in-game panels; remaining regions; documentation; the content pack published with `release-assets.py` | M | Preflight on both projects; documentation checklist |
| M8 | Folk: inventory MakeHuman's detail targets; sculpt the missing modifiers and corrective targets; `parts.py` for horns and tusks; palettes and the skin colourising; the six non-human folk; the extreme-body tests | L | A sheet of every folk at its height and build extremes, walking |

M8 follows the human pipeline and is separate work. M6 does not depend on M1 to M5: it needs only the VRM skeleton and the UAL clips. It can start after M0,
in parallel.

## Risks

| Risk | Effect | Handling |
|---|---|---|
| 100 unique skinned meshes cost more than measured | Draw cost at 2,000 people | Crowd mode and the lattice are in the design; M0 sets the lattice size |
| Texture memory | 100 unique atlases are 560 MB | Crowd-mode sharing, compression, budgets reported by the generator |
| Garment intersections at extremes | Visible skin through cloth at heavy, muscular or child bodies | Ease per garment, a push-out pass, a geometric fit test across the corners |
| Authoring volume for the clothing kit | M4 is the longest item | A small kit first (about 12 pieces) with parametric shells; painted layers cover most of the cheap tiers |
| Target data licence is not CC0 as shipped | D3 fails | M0 stops the plan there; the alternative is a smaller hand-built shape set on `hm08` using Blender's shape keys |
| Monocular depth and twist | Wobbly arms, wrong forearm roll | Extra keypoints, joint limits, temporal filters, accuracy tested on the synthetic round trip |
| Foot skating | Clips look wrong on the ground | Contact detection and IK; measured with `oglc-gait` |
| Pose weights licence forbids redistribution | Backends cannot ship | They never ship; the user installs the runtime and the package downloads or the user points at weights |
| Stereotyped correlations | A population reads as caricature | Tables are data with sources, tendencies are probabilities, and every value is overridable per person or per population |
| Live rebuild too slow for a drag | Sliders feel laggy at level 0 | The four tiers, the 16 ms budget measured in M1, and a lower level of detail while dragging |
| Changing rest pose under a playing clip | A pop or a wrong stance when the skeleton changes | Clips carry rotations only; a pose-continuity test; `LiveFigure` rewrites the rest data and the bind matrices together |
| Folk authoring volume | About 25 modifiers, corrective targets and two part types, then per-folk tuning | Generic modifiers shared by all folk and by `distinct`; most ear, nose, brow and eye modifiers may already exist in MakeHuman's detail targets (M0) |
| Linear target sums at folk extremes | Flipped or stretched triangles on a dwarf, gnome or orc | Corrective targets and the geometry test |
| Garments against ears and horns | Hoods and helms through horns and long ears | Keep-out volumes, clearance variants, the folk fit test |
| Retargeted clips on extreme proportions | Foot skating, arms through the torso on a short-limbed or long-armed body | Hip-height scaling, `Gait`, foot-contact IK, the per-folk gait test |
| Hair cards look flat | Close-up quality | Level 0 hair can be mesh from the kit; cards are for the long tail of styles |

## Spike results (2026-11-07)

The spike was a window with 41 sliders and a live MakeHuman body on the engine's overlay UI, covering
the shape space (D3) and the editor's slider path (D11). It has moved to the `openglcontext_people`
repository (2026-11-07, a checkout in the workspace root with no remote yet); its README is
[openglcontext-people/README.md](../../openglcontext-people/README.md). The modules built so far: `bodyshape`,
`clothing`, `rigging`, `clips`, `motion`, `figure`, `skins`, `export` and `generate`, with the editor
in `editor/` and the commands `oglc-people`, `oglc-people-fetch` and `oglc-people-editor`. The
layout above is the target; `spec`, `population`, `wardrobe` and `folk` are not started.

- Fact 1 is settled. The base mesh, the targets and `macro.json` are CC0 1.0: MPFB's `LICENSE.md`
  section C lists "base mesh and proxies, targets and modifiers, clothes, rigs" as CC0 assets and
  the Python as GPL-3.0. The spike reads data only. The data directory is fetched with a sparse
  checkout of about 45 MB.
- The macro scheme is in the data. `macro.json` names each macro's states and their segments and
  lists the combinations (`racegenderage`, `genderagemuscleweight`, and the same with proportions or
  height). A combination's weight is the product of its states' weights, and the three ancestry
  weights multiply into `<race>-<gender>-<age>`. The file pads its outer bounds by 0.01, so a state
  sits at the bound clamped to 0 and 1; reading the bounds literally gave a gender of 0 one percent
  of the male target, and the spike's test caught it. There are no proportions targets for babies.
- The detail sliders are in the data too: `target.json` lists each category with its opposite
  targets and whether it is sided, which gives 41 usable sliders without a line of per-slider code.
  The spike uses 32 of them.
- Shaping a body costs 4.5 ms with the targets cached (13,380 body vertices, 348 macro targets of
  200 MB). A target costs about 40 ms to read, so the spike reads all of them on a thread at start
  (1.9 s). The M1 budget of 10 ms is met with room.
- `PBRMesh.set_vertices` rewrites a mesh's vertex buffers in place, so the live update path exists
  for an unskinned figure. `ui.generate.page_for` builds a slider page from a node's fields and
  `UI_HINTS` with no widget code. Both matter for `LiveFigure` and the schema page builder.
- An OBJ's texture origin is the lower left and `ImageDataTexture`'s is the upper left; the spike
  flips V.
- The skins in the pack fit the base mesh's UVs, and the eye patch in them is what the helper eyes
  map to.

- The same spike now dresses and animates the figure. Garments and hair from the MakeHuman pack
  are fitted by their `.mhclo` bindings (a vertex bound to three base vertices with weights and an
  offset, scaled by the body's own measurements) and follow every slider with a gather and a sum.
  The format has quirks the loader handles: keywords can follow the `verts` line, `delete_verts` lists
  the body vertices a garment hides, and the offsets scale by a ratio of two named vertices' distances
  to the distance the garment was authored for.
- The rig is MakeHuman's `game_engine` rig (Unreal-style bones, CC0 data). Each bone's head is the
  middle of a helper vertex group on the base mesh, so joints follow the shape, and its weights file
  gives the skin. Renamed to VRM bones with identity rest rotations, one retargeting of the 43
  Quaternius clips (`grass-clumps/retarget.py`, directions mode, 0.4 s) serves every body, with the
  hips' travel scaled by hip height.
- A generated figure is an engine `CharacterModel`. The exported `.glb` loads with the `Humanoid`
  resolved and all clips present, the engine's skinned positions agree with the editor's CPU skinning
  to 4e-7 m, and `oglc-view` plays it on the GPU path. `openglcontext-people/tests/test_export.py` holds this.
- CPU skinning of body, eyes, hair, outfit and shoes (25,000 vertices) takes about 5 ms, so a
  slider moves a figure that is walking. That is the work `LiveFigure` takes onto the GPU.
- Open from the spike: a hat does not trim the hair under it; foot contact on bodies of other leg
  lengths is not measured; garments have no colour variants; loading a garment costs 100 ms, so
  the editor reads them on a thread at start.

Usability notes from using it are in the `openglcontext_people` README: unitless height, linked ancestry
controls, a tab bar widget, presets, units and named ends on sliders, undo and save.

## Clothing assets: licence audit (2026-11-08)

The asset-pack pages at static.makehumancommunity.org list a licence per pack and per asset. The
`.mhclo` file of each garment declares its own, and the two disagree. Seven CC0-labelled packs
(`shoes01`, `skirts01`, `pants01`, `shirts01`, `dress01`, `hats01`, `suits02`) were downloaded from
files.makehumancommunity.org and every `.mhclo` header read. Nine files say `license AGPL3` in their
header while the page lists them as CC0:

| Pack | Files whose header says AGPL3 |
|---|---|
| shoes01 | grinsegold_female_pirate_boots, scailman_gogo_platform_boots, scailman_semitransparent_water_boots |
| skirts01 | frankyaye_mini_skirt_01, frankyaye_mini_skirt_02 |
| hats01 | jujube_newsboy_cap, jujube_bag_on_head, grinsegold_uncle_joshis_hat |
| shirts01 | skalldyrssuppe_tube_top_funky_colors |
| dress01 | wdg_mycenaean_tunic |

`pants01` and `suits02` are CC0 in every file. `Garment.load` reads the header and raises
`LicenceError` for any licence not in `allowed` (CC0 by default), so the catalogue cannot offer one of
these by accident. The system-assets pack and the five CC0 files that name `CC-0` or
`CC0` in a comment are read the same way.

The CC-BY packs (`shoes02`, `shoes03`, `skirts02`, `pants02`, `pants03`, `shirts02`, `shirts03`,
`dress02`, `dress03`, `hats03`, `suits03`) are permissive and need the author's credit. They are not
downloaded: using them needs a credits list shipped with the figures (the glTF `asset.copyright`
and a `CREDITS` file in the content pack), which is a decision for review.

The MakeHuman community's forum and asset repository were taken down on 2026-10-21; the static site
with the asset-pack pages and the GitHub repositories remain. The pack zips are on `files` and
`files2`, which the notice does not mention, so the audited zips are kept in `blender-asset-packs/`.

What the CC0 packs hold, against the wardrobe in this plan:

- Boots: `culturalibre_hero_boots_1` to `5` and `heroine_boots_1` to `4` (flat-coloured costume
  boots; `heroine_boots_1` is thigh high), `culturalibre_male_boots` (brown, turned cuff),
  `toigo_ankle_boots_male` and `_female`, `toigo_stiletto_booties`, `cortu_floppy_overknee_shoes`
  (thigh high, dark suede). None has laces or buckles in its geometry.
- Skirts: `toigo_long_full_skirt`, `toigo_tiered_skirt`, `toigo_tiered_mini_skirt`,
  `toigo_skirt_with_lace_ruffle`.
- Pants: `toigo_wool_pants`, `toigo_harem_pants` (the balloon cut), `cortu_cargo_pants`, jeans shorts.
- Tops and dresses: `toigo_bodice-style_top`, `toigo_fisherman_sweater`, camisole and halter tops,
  `toigo_bodice_dress_with_lace_ruffle_skirt` and ten more dresses. No linen shift, vest, coat or apron.
- Hats: `hats01` holds a cloche, a Christmas cap and `toigo_maga_hat`. Nothing medieval.
- `suits02`: `donitz_monk_robe` (four hood states), `rehmanpolanski_viking_boots`, `_pants` and
  `_tunic`, all CC0.
- No file in the CC0 packs is named goth. The goth look is in the shapes available: thigh-high boots,
  stiletto booties, bodice tops and dresses, long full skirts, lace ruffles.
- Vests, leather coats, trench coats and aprons exist only in CC-BY packs (`dress02`
  `elvs_ladies_apron`, `dress03` `punkduck_winter_coat`) or not at all.

## Made-to-order clothing: the first boot (2026-11-08)

`openglcontext_people.tailoring` and `.wardrobe` build a garment from a pack garment. The first recipe,
`boots_calf_laced`, starts from `madmanny_tight_leather_boots` (CC-BY, 928 vertices): it is cut to a named
height, its leather is tinted, and laces with a knot and two tails are bound to it.

- A cut moves the vertices above the plane onto it, so the rim is a clean edge whatever the garment's rings
  were, and keeps every vertex's binding, so the cut follows any body. Triangles wholly above the plane go.
- New geometry made on the neutral body (laces, buckles, straps) is bound by copying the binding of the
  nearest vertex of the garment it goes on and solving for the offset, so it follows the body and skins to
  the same bones. It is a garment of its own because its material differs.
- A body triangle is hidden when any corner is deleted. At a boot's rim that hid up to 2 cm of skin above
  the leather, because the triangles are 2.5 cm to 8 cm long. A garment now carries a `ceiling`, the
  lowest point of its rim, and no body triangle reaching above it is hidden.
- The licence audit was repeated for `shoes03`, a CC-BY pack: `maciekg_leather_boots` and
  `scailman_low-heeled_boots` say AGPL3 in their headers and are refused. CC-BY garments are accepted and
  their credit lines are written into the glTF's `asset.copyright` and `asset.extras.credits`.

## Layering, secondary features, muscle and ancestry (2026-11-08)

- A garment worn over another hides what it covers of it. A triangle of the lower garment is covered when two
  of its corners, or its middle, lie within 3 cm of the upper garment's surface and no more than 12 mm outside
  it, below the upper garment's rim. Loose trousers hanging clear over a boot top are not covered. Boots over
  trousers and a hat over hair use it; the hair-under-a-hat item of the spike's open list is closed.
- MakeHuman's breast macros (cup size and firmness) have targets for the female body only, combined with gender,
  age, muscle and weight like the other macros; the breast, nipple, buttocks and hip details are detail sliders.
  The editor has Chest and Hips pages for them.
- The muscle macro at its maximum moves a body by at most 5 cm and 3 mm on average, against 11 cm on average
  between the genders. The slider's upper half continues past the maximum to 1.5 of the macro.
- The base-mesh targets behind the unclothed figure's chest read as male at gender 1; the breast-like shape on a
  male figure was a swimwear band painted into the skin for every body, now only on female skins.
- Ancestry shapes blend smoothly. The skin picture was chosen by the largest ancestry and flipped at the
  crossover; it is now a blend of the three in steps of 5%, and the three sliders add up to one.

## Eyes, hair, tucked cloth and posture (2026-11-08)

- The figure drew the base mesh's helper eyes with the skin picture, so every figure had blank white eyes. The pack's low-poly
  eyes (172 triangles, both eyes in one mesh) bind each vertex to one base vertex, and have an iris picture per colour
  (`eyes/materials/<colour>.mhmat`: blue, bluegreen, brown, brownlight, deepblue, green, grey, ice, lightblue). Eye colour is a
  setting, brown by default. Eyebrows and eyelashes (`eyebrows/`, `eyelashes/` in the same pack) are not drawn.
- The pack's hair is mesh-heavy and brittle: bob01 8,474 triangles, braid01 5,518, ponytail01 5,352, long01 4,108, short01 3,678,
  short04 1,050. Decimated to a share of the budget it falls apart below about 800 triangles. At `high` hair is reduced to a
  4 mm deviation and counted first, with the rest shared among the other parts. At `medium` the hair mesh is dropped and the skin
  under it is painted in its colour. A hair-card generator, as the plan's layout describes, is what replaces this.
- Hair shininess in the material files is 0.96 for a lit-sphere shader the engine does not have, which a metallic/roughness
  material turns into plastic. Hair is rough (0.72) with specular 0.35 and a sheen of 0.4 of its own colour, and 3 mm off the scalp
  along the body's normal, which stops it fighting the skin.
- Cloth cut under a garment worn over it left a hole between its new edge and the body. The edge is bridged to the skin 3 cm
  below it (`layering.trimmed_under(..., body=...)`).
- The retargeter's `directions` alignment pointed each target bone where the library's bone pointed. The rig's spine joint sits
  3 cm behind the pelvis (the library's 16 degrees in front), so the pelvis turned 36 degrees more than the clip says. The
  trunk bones are held to the library's own turn from rest (`Retarget(hold_rest=...)` in `grass-clumps/retarget.py`); the pelvis
  is 5 degrees from where it rests, and the whole trunk leans 12 degrees in `Idle_Loop` against the library's 7. A gain on the
  spine bones changed the numbers and not the picture, and was left out.
- The swimwear painted into the skin showed along every hem; it is painted only on a figure with no outfit.

## Peasant garb (2026-11-08)

The modern outfits and the printed dresses of the packs could not be judged as medieval clothing. The garments of the packs that
are usable were found by rendering each one, and plain cloth was made for the rest.

- Usable as shipped: `donitz_monk_robe` and its hoods, `rehmanpolanski_viking_tunic`, `_pants` and `_boots` (a mail print on the
  tunic), `punkduck_medieval_dress` (CC-BY), `elvs_male_flat_cap1` (CC-BY), the medieval and ankle boots.
- Right shape, wrong print (floral, zebra, modern knit): the shift dress, camisole dress, long full skirt, bodice top, peasant
  blouse, apron, winter coat, trousers and beanie. They are given plain cloth by a `Dyed` recipe: a tiling woven picture
  (plain, twill, knit or satin weave, per-thread variation, slow dye mottle) in a dye colour, with the fabric's roughness and, for
  silk, a sheen. Cloth is 1,024 pixels; its threads are 3 to 6 pixels, so a garment's weave is several millimetres at a metre of
  garment per picture.
- Not usable: `elvs_dirty_lil_maid_bonnet` and `elvs_charity_veil1` (alpha cut-outs read as fragments), the AGPL3 files of `hats03`
  (`elvs_witchy_hallows_hat1`, `maciekg_wizard_hat`), `punkduck_sun_visor_sports_visor` (no licence in its header). The header of
  `drednicolson_asymmetric_tunic_and_sash` says `CCBY`, now read as CC-BY; that female tunic and sash is not yet rendered.
- Slots: the wardrobe has `top`, `bottom`, `outfit` (one piece), `over` (apron, pinafore, coat), `shoes` and `hat`. An
  `over` garment is a layer above the others: it hides what it covers of them.
- Eight named outfits (`wardrobe.OUTFITS`) dress a figure from one choice. Colours, hair, age and build vary around them; the
  population sampler picks the colours from the dyes.
- Community assets are less regular than the system ones: some `.mhclo` files have no `x_scale`, `y_scale` or `z_scale` line (no
  scaling along that axis) and one texture does not decode (the garment keeps its colour).
- The apron is 54,000 triangles of thin sheets and does not reduce well; a cleaner apron is a candidate for a made garment.

## Aprons, lace-up shirts, pantaloons and vests (2026-11-08)

- The pack apron (54,000 triangles) is replaced by `shells.front_panel`: a grid raycast onto the body and the garments
  beneath it, bound to the base mesh, so the triangle count is the grid's. Bib, smith and waist styles (`wardrobe.APRONS`).
- Cloth that hangs is bound to the body at `shells.HIP_LINE` instead of to the nearest triangle, which below the crotch
  belongs to one leg or the other and tore the hem across in a pose.
- Lace-up blouse (`punkduck_lace_up_blouse`) and balloon pantaloons (`toigo_harem_pants`) are `Dyed` recipes.
- `Vest` cuts a shirt (`elvs_crude_t-shirt_male`) to a vest: sleeves cut at the shoulder, a V at the front, a level hem
  from `tailoring.cut_below`. It stands 2.2 cm clear. Letting it cover nothing was tried; a blouse bulging past the vest
  then shows through it, so the shirt is still trimmed under the vest and its hem is toothed.
- Armour: the packs hold no body armour; their helmets are fantasy or AGPL3. `armour.py` makes plate as tubes round a bone
  (forearm, shin, upper arm, neck) or the spine: each ring stands a plate thickness outside the furthest of the body and what
  is worn under it within reach of the axis, smoothed without dipping into it. Pieces are bracers, greaves, three-lame
  pauldrons, a gorget and a cuirass; kits (`bracers`, `pauldrons`, `greaves`, `cuirass`, `fragments`, `plate`) in steel, iron
  and bronze are `over` recipes, 6 rings by 20 at `high` and 3 by 8 at `medium`, with one lame a shoulder. Metals are a `brushed` fabric with
  `metallic` 1, which the editor and the exported glTF now carry. Helmets, shields and a hinged back are open.
- Hair (`hair.py`): `Head.of` measures the skull from the body's vertices (the reach along a direction from the eye-level
  centre, from the vertices within 5 degrees, or the nearest in angle where they are sparse); a cap of 7 rings by 28 stands
  10 mm off it and cards 14 mm. Cards are ribbons textured from one atlas (four locks with alpha-cut ends, plain strands for the
  cap, a plait pattern for ropes, a leather tie), held at the scalp point they grow from so they move with the head. A first
  version stood 2 to 3 cm off the skull and read as a hat; the radius is now a ray-cast one and the clearances 10 and 14 mm.
- Styles: flowing (to 20 cm and 42 cm below the ear), high and low pigtails, coiled braids over the ears, a crown braid and a
  plait. 1,900 to 2,600 triangles each.
- Open: the cap is a smooth shell with a visible edge, card roots at the crown stand up in shards on `flowing`, the crown braid
  is ragged, hair is `high` only, and armour shells.

## Layering by occlusion, stitched trims and cloth that follows the legs (2026-11-08)

Review of the editor in poses (kneeling, crouching, walking) showed skin through cloth at shoulders, elbows, knees,
breasts and stomachs, a hole at the monk's neck, ragged trims under vests, and aprons rigid at the hips while the legs
moved through them. Animation is played by the engine from the skeleton, so nothing can be solved per frame: the fixes
are static data.

- Skin is hidden by occlusion (`layering.covered_skin`, rays from `rays`). A skin triangle is hidden when rays from
  its corners, along the normal and four directions 40 degrees from it, leave through cloth within 8 cm (or the cloth
  is within 4 cm behind the skin), and every neighbouring vertex is covered too. A garment's own list of the skin it
  replaces counts only where cloth is straight in front of the skin within 30 cm. Skin that no cloth encloses is
  drawn, which removed the hole at the neck; the cone and the ring of skin left at an edge keep a slit from opening
  at a loose vest. A reach of 2 cm left the feet visible inside boots (534 triangles at rest, 99 at 8 cm).
- A garment is trimmed where the one over it lies against it, and a triangle with a corner past an open edge of the
  upper garment (a rim, lapel, strap or neckline, found from the nearest place on the surface) stays. The single rim
  height is gone, so straps no longer leave a coincident shift behind.
- A trimmed edge is stitched: its vertices are joined to the nearest open edge of the covering garment within 6 cm
  (a rim, a lapel), otherwise to the skin, so the surface between the cut cloth and the cloth over it is solid.
- A top is worn over a bottom (layers: bottom, then top and one-piece outfit, then over, shoes and hat), so a sweater
  covers the waist of the trousers and trims them there, as it is normally worn.
- Panels (aprons, pinafores) are held at the hips where they start to hang and at both thighs lower down, with the share
  of each leg changing smoothly across the middle (`tailoring.bind_blended`). The hem moves as a skirt does, with no
  shear between the legs.
- The muscle slider applies the arm, shoulder, leg and back muscle targets as well as the macro.
- Removed from the catalogue: the flat cap, the bodice and camisole tops, the cap recipes; `bodice_and_skirt` preset. The
  fisherman's sweater is offered in neutral wool. `sentry` and `drover` are bareheaded.

Measured with a ray audit at rest (rays from 13 directions, 1.2 cm apart; cm2 summed over directions), before and after:

| Preset | See-through holes in the body | Skin against cloth within 2 mm |
|---|---|---|
| pirate | 302 to 17 | |
| monk | 49 to 1 | 25 to 19 |
| thief | 0 to 7 | 321 to 37 |
| shepherdess | 91 to 48 | 73 to 61 |
| drover | | 30 |

Open: the cap is a smooth shell with a visible edge, card roots at the crown stand up in shards on `flowing`, the crown braid
  is ragged, hair is `high` only, and armour shells.

## Layering by occlusion, stitched trims and cloth that follows the legs (2026-11-08)

Review of the editor in poses (kneeling, crouching, walking) showed skin through cloth at shoulders, elbows, knees,
breasts and stomachs, a hole at the monk's neck, ragged trims under vests, and aprons rigid at the hips while the legs
moved through them. Animation is played by the engine from the skeleton, so nothing can be solved per frame: the fixes
are static data.

- Skin is hidden by occlusion (`layering.covered_skin`, rays from `rays`). A skin triangle is hidden when rays from
  its corners, along the normal and four directions 40 degrees from it, leave through cloth within 8 cm (or the cloth
  is within 4 cm behind the skin), and every neighbouring vertex is covered too. A garment's own list of the skin it
  replaces counts only where cloth is straight in front of the skin within 30 cm. Skin that no cloth encloses is
  drawn, which removed the hole at the neck; the cone and the ring of skin left at an edge keep a slit from opening
  at a loose vest. A reach of 2 cm left the feet visible inside boots (534 triangles at rest, 99 at 8 cm).
- A garment is trimmed where the one over it lies against it, and a triangle with a corner past an open edge of the
  upper garment (a rim, lapel, strap or neckline, found from the nearest place on the surface) stays. The single rim
  height is gone, so straps no longer leave a coincident shift behind.
- A trimmed edge is stitched: its vertices are joined to the nearest open edge of the covering garment within 6 cm
  (a rim, a lapel), otherwise to the skin, so the surface between the cut cloth and the cloth over it is solid.
- A top is worn over a bottom (layers: bottom, then top and one-piece outfit, then over, shoes and hat), so a sweater
  covers the waist of the trousers and trims them there, as it is normally worn.
- Panels (aprons, pinafores) are held at the hips where they start to hang and at both thighs lower down, with the share
  of each leg changing smoothly across the middle (`tailoring.bind_blended`). The hem moves as a skirt does, with no
  shear between the legs.
- The muscle slider applies the arm, shoulder, leg and back muscle targets as well as the macro.
- Removed from the catalogue: the flat cap, the bodice and camisole tops, the cap recipes; `bodice_and_skirt` preset. The
  fisherman's sweater is offered in neutral wool. `sentry` and `drover` are bareheaded.

Measured with a ray audit at rest (rays from 13 directions, 1.2 cm apart; cm2 summed over directions), before and after:

| Preset | See-through holes in the body | Skin against cloth within 2 mm |
|---|---|---|
| pirate | 302 to 25 | |
| monk | 49 to 0 | 25 to 25 |
| thief | 0 to 3 | 321 to 101 |
| shepherdess | 91 to 55 | 73 to 85 |

Open:

- Pose penetration (a knee through a skirt, an elbow through a sleeve, a leading leg through an apron). A sweep that
  skinned the garments to fourteen poses from the clips and lifted each vertex by the depth it sank into the body or
  the garments under it was built and removed: lifts of up to 10 cm left the skin-through-cloth measure where it was,
  and it added several seconds to dressing. Hiding the skin the cloth encloses (above) removed the flesh patches seen
  through sweaters, trousers and boots in walking, dancing and kneeling poses.
- Garment against garment still shows coincident surfaces (shepherdess blouse, vest and skirt): about 250 cm2 in the audit.
- Hoods and cloaks in several styles and colours. Travellers wear them: the monk hood exists as three pack garments
  only, and cloaks are not made yet.
- The Quaternius library has one walk and one formal walk; a feminine gait needs a retarget adjustment or another library.
- Guards: the Viking tunic is closer to a sentry's dress than a peasant's; `sentry` wears it in grey wool.
- A toothed shirt hem under vests; `workpants` billowing past aprons; trimming works on whole triangles.

## Decided in review

- 2026-11-07: the wardrobe is fantasy styling with no historical or gender rule (D9).
- 2026-11-07: humans are built first. The other folk are M8, after the human pipeline.
- 2026-11-07: non-humanoid body plans and wings are not planned.
- 2026-11-07: tails are deferred, along with their driver and the garment port. A later change adds them.

## Questions for review

1. D4: build on the `hm08` body rather than on the Quaternius bodies, given what it buys (every shipped
   asset fits it, children and the old are real shapes) and what it changes (the figures stop sharing a
   face and hands with hill-runner and twig-bb).
2. D1 and D2: two new repositories, or one.
3. D7: person as a record first and a node in M7, or a node from the start.
4. The initial profession list and the styles to cover first. This plan proposes `fantasy` and `english`
   first, then the other three `openglcontext-towns` styles.
5. The default coverage of the base layer under cut-away garments, and whether it is a per-world or a
   per-person setting.
6. Whether children are in scope for crowds. The targets cover them; the wardrobe and the locomotion
   (shorter stride, faster cadence) need their own rows.
7. Whether a live webcam preview is wanted in M6b or only files.
8. Where the authoring Blender scripts live: `grass-clumps/` with the others, or inside `openglcontext_people`.
9. Whether the editor offers a text box that sends a description to an LLM through a callable the user
    supplies (off by default, no client shipped), or only takes pasted JSON.
10. Whether an in-game customiser panel is part of this plan or waits for the first game that needs it. The
    plan builds its parts (schema page builder, `LiveFigure`) either way.
