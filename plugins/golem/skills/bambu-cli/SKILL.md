---
name: bambu-cli
description: "Work with Bambu Studio projects from the shell instead of the app: slice a 3MF with the Studio command line and read each plate's time, grams and per-filament load and unload time, copy a project with settings changed to compare variants (layer height, flush amount, flush into infill, prime tower position), and read sliced G-code to find where color swaps and time go, or to prove whether something in the preview is real plastic. Pairs with the app-driving and Blender skills; never presses Print. Triggers on: '/bambu-cli', 'slice it from the command line', 'how long will this take', 'why is this print so slow', 'too many color changes', 'cut the print time', 'compare slicer settings', 'is that white dot real', 'what will actually print', 'analyze the gcode', 'per layer filament', 'small text prints as dots'."
---

# Bambu Studio from the command line

Studio's own binary slices headless, and a sliced project is a zip holding the G-code and a
summary. That is enough to compare settings, count swaps and check what prints without
touching the app, which matters when someone else is using it or a print is running.

The scripts are in `scripts/`. Run the plain ones with `python3 -I`, so a stray file in the
working folder (an `inspect.py`, a `json.py`) cannot shadow a standard module.
`gcode_topview.py` needs numpy and matplotlib; use any Python that has them.

## Slice and read the result

```bash
python3 -I scripts/slice.py <project.3mf> [<out.3mf>] [--plate N] [--json]
```

Per plate it prints time, grams, and per filament slot the grams, the nozzle group it was
given and its load and unload seconds. The script makes every path absolute, because the CLI
refuses a relative output with "Unable to open the file ...tmp".

What the numbers mean:

- **Load and unload seconds are the swap cost.** Roughly 29 s each per swap on an AMS. Two
  slots in the same nozzle group that share many layers swap on every one of those layers,
  plus a flush. A slot alone on its nozzle shows one load and nothing else.
- **On a two-nozzle printer the grouping is per plate.** "Auto For Flush" can pair different
  slots on different plates of the same project, so read the groups for each plate rather than
  assuming them.
- **A failed slice leaves no output.** The script prints the log tail. "gcode path conflicts
  found between WipeTower and <object>" means the prime tower, which appears as soon as a plate
  has two filaments, lands on a part: move the part or the tower (below).
- **The CLI and the app can slice the same file differently.** The CLI reads every value in
  `Metadata/project_settings.config`. The app keeps only the keys listed in
  `different_settings_to_system[0]` and reloads the rest from the system preset. A project
  setting written into the file without adding its key to that list is silently dropped in the
  app (one badge plate lost its interface shells and 25% infill this way and failed). After
  editing project settings by script, add each key to the list, or pin the setting on the
  objects, and check that the app's grams for the plate match the CLI's.
- **"Nothing to be sliced"** means every object sits off the bed. Positions are bed
  coordinates in mm, from the front left corner.

## Variants

```bash
python3 -I scripts/settings.py <in.3mf> --show layer_height flush_multiplier flush_into_infill
python3 -I scripts/settings.py <in.3mf> <out.3mf> layer_height=0.28 flush_multiplier=0.6 flush_into_infill=1
```

A plain value given to a list setting fills every entry (`flush_multiplier` has one per
nozzle). JSON values pass through, so `'wipe_tower_x=["30"]'` sets one plate's tower. The copy
drops old G-code, so slice it fresh. Slice each variant and compare.

The levers for a slow print, and what each costs. The general ones at the bottom were measured
on one 8.1 h, 109 g plate; together they took it to 7.9 h and 98 g, so expect minutes, not hours:

| Lever | Saves | Costs |
|---|---|---|
| Thicker layers | Fewer layers, so fewer swaps per color boundary | Coarser steps on slopes and small features |
| Lower flush multiplier | Purge time and grams per swap | Risk of a light color tinted by the previous one |
| Flush into infill | Purge grams, little time | Nothing visible on parts with sparse infill |
| Different slots per nozzle | Turns slow swaps into fast nozzle changes | Depends on which colors share layers |
| Model change: one color per nozzle above some height | Swaps go to zero there | A design decision for the person |
| A short test piece instead of a full-height one | Hours of test time | Tests only the layers it includes |
| `sparse_infill_density=10%` | About 3 min of 8.1 h, and grams | Weaker interior; fine for display parts |
| Top 5 and bottom 4 shell layers | About 7 min of 8.1 h | Thinner skins; watch for pillowing on wide flat tops |
| `filament_prime_volume=15` | About 4 min of 8.1 h | Less priming before each new filament |
| Arc fitting | Nothing measurable | Nothing; not worth a variant |

These are choices for the person; slice the options and show the numbers rather than
picking one.

## Inlaid text

Small text inlaid into a face (a few millimetres tall, on a 0.4 mm nozzle) can slice as broken
dots with the classic wall generator: strokes thinner than two lines get gaps or vanish, and
the preview hides it well. Slice inlaid text with:

```bash
python3 -I scripts/settings.py <in.3mf> <out.3mf> wall_generator=arachne initial_layer_line_width=0.42
```

Arachne varies the line width to fill thin strokes, and a first layer line near the nozzle
width keeps strokes on the first layer from merging into or dropping out of a wider line. On
one test, 3.2 mm Arial Rounded Bold on a 0.4 mm nozzle printed as dots with `classic` and a 0.5
first layer line, and every letter whole with these two changes. Check it before printing with
the top view limited to the text layers, for example `--zmax 0.5` for text on the first
layers.

## What prints where

```bash
python3 -I scripts/gcode_layers.py <sliced.3mf> [--plate N] [--top K] [--by-feature]
<python with numpy> -I scripts/gcode_topview.py <sliced.3mf> <out.png> [--plate N] [--box x0,y0,x1,y1] [--zmax Z]
```

`gcode_layers.py` prints extrusion per slot per layer and totals: layers per slot, layers
with more than one slot, tool changes. `gcode_topview.py` paints the topmost filament at
each point from extrusion moves only, in the project's colors; `--zmax` stops at a height.

```bash
python3 -I scripts/support_audit.py <plate.gcode> <tool> <zmax> [--min-air PCT] [--where]
```

`support_audit.py` answers "what does this print on": per layer, the feature under each point
of one tool's extrusions, or AIR. Run it when islands look unsupported in the preview, on the
G-code of the slice the person will print (unzip `Metadata/plate_<n>.gcode` from the sliced 3MF).

Facts about the G-code these rely on:

- Tool lines read `T<n> H-1` and count from zero, so `T4` is slot 5. Values above 250 are
  internal and not a filament.
- `; Z_HEIGHT:` starts each layer and `; FEATURE:` names what follows (Outer wall, Bottom
  surface, Prime tower, Brim).
- Extrusion amounts are written without a leading zero (`E.0345`). A pattern that expects a
  digit after `E` silently misses most moves.

**Studio's preview draws seam markers as small light dots**, stacked into a column on every
cone, pole and post when the seam is aligned. They look exactly like white plastic. Before
changing a model over dots in the preview, check the top view or the layer table: a marker
never shows there. The display option to hide them is **Seams** in the preview legend.

## Report back

Per plate: time, grams, the swap seconds per slot, and any warning or conflict. For a
variant comparison, a table of variant against time and grams, then what each change risks.
