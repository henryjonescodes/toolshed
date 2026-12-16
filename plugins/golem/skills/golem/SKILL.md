---
name: golem
description: "Entry point for golem, the agentic 3D toolkit: route a request from idea to model to print across the stage skills (code CAD with build123d, gridfinity bins, the Blender round trip, the Bambu command-line slicer, the Bambu Studio app), and move models between those programs. Installs and refreshes golem's environment in ~/.golem in one command, writes and reads the .cad.json part manifest, regenerates parts from edited params, and proves a rebuilt part matches the old one. Triggers on: '/golem', 'make me a part', 'design and print', 'new design', 'I want to print', 'set up golem', 'install the cad tools', 'the cad venv is gone', 'golem is not installed', 'open this in blender', 'regenerate the part', 'does it still match', 'model this for my printer', 'gridfinity bin for', 'model my house', 'diorama', 'multicolor model', 'show it in the viewer', 'let me comment on the model'."
---

# golem

One path from a request to a model and a print. The stages are separate skills; this one says which to use
when, owns golem's environment and the part manifest, and holds the checks that join stages.
Why each piece is the way it is: `references/design.md`.

## Route the request

| The request | Stage | Skill |
|---|---|---|
| A precise functional part: fits, holes, threads, a bracket | Model in build123d | code CAD |
| A gridfinity bin, insert or baseplate | `golem.gridfinity` on cq-gridfinity: compartment bins with Cullenect label sockets, labels on gflabel's Cullenect body, trays, edited baseplates | code CAD (its gridfinity reference) |
| A stylized scene in a few filament colors: a house, a diorama, a figure built from simple forms | The scene kit (`golem.scene`), reviewed in the golem viewer | this skill, below |
| A look: text, art, sculpted shapes, a badge | Model in Blender, or a Blender Python script | Blender round trip |
| Review a part, change it by hand, set plates and colors | Open in Blender, edit, export | Blender round trip |
| Time, grams, swaps, a settings variant, what the G-code really does | Slice from the command line | Bambu command line |
| Downloads from MakerWorld, the Studio app itself | Drive the app | Bambu plate batch |

A job usually runs the whole row: model, manifest, Blender for review, export, slice, report.
The person presses Print.

## Review loop: how the person and the agent work on a model

Every model the person should look at goes through the golem viewer. It is the one place their
feedback comes from: they pin notes on the model and press **Send to agent**.

1. Build the model. `emit()`, `finish()` and the scene kit all write a `.glb` in the models folder.
2. Show it (the viewer section below says how to start it) at `?f=<path from the models folder>`.
3. Start this in the background, so sending the notes wakes the session:

   ```bash
   ~/.golem/venv/bin/python -m golem review wait <model.glb or project folder>
   ```

4. When it returns, read each note and open its screenshot: it shows what the person saw, with
   the pin on it. `point` is in the script's Z-up coordinates and `part` names the part.
5. Make the changes, rebuild (the viewer reloads by itself), then answer every note with
   `python -m golem review reply <model.glb> <n> "what changed"`. The person resolves notes; never
   resolve or edit them for the person.
6. Start the wait again. `review list` shows open notes without waiting, which is the first thing
   to run when picking up a model from an earlier session.

`python -m golem` lists the other commands.

## Scene kit and the review viewer

For a model assembled from many simple parts, a Python script with the scene kit iterates far
faster than Blender scripting: a rebuild takes under a second and the viewer reloads it. Start
from `templates/scene.py`.

```python
from golem.scene import Scene, Wall, box, hull, prism, cyl, ball, holes_row, lattice2d
sc = Scene("house", {"white": "#f3f1ea", "gray": "#62666e"})   # slots in print priority
sc.add("porch/deck", prism(footprint, 0.75, 0.9), "gray")       # group/name, mesh, slot
sc.finish(mm_per_unit=1000 / scale)
```

- Parts are named `group/name` and carry one slot each: a material in the GLB, a filament or
  part color when the scene is made physical. `Scene(name, palette, unit="m")` records the model
  unit; the viewer's ruler reads it.
- `Wall(p0, p1)` places 2D shapes on a vertical plane (windows, railings, lattice), its normal
  on the right of p0 to p1. `holes_row` and `lattice2d` cut balusters and skirts as one slab.
- `palettes={label: {slot: "#hex" or {"name", "color"}}}` adds alternate colorings the viewer can
  switch to (key `p`): the spools on hand, a night scheme, a brand. `filaments=` is shorthand for
  the `print` palette.
- Flags: `--png` renders quick views through headless Blender, `--blend` saves a `.blend`.
- Show a cheap blockout first (a `detail=0` param that skips fine trim), then the detailed pass.
  Keep windows and doors at every detail level; a house without them stops reading as one.

When the scene becomes a physical object (a print is the common case), pass its scale to
`finish(mm_per_unit=...)`. Derive the scale from a target size (for a plinth, its diameter over
the model's), not the other way round.

- `--print` writes one watertight STL per slot in mm; slot order is priority where bodies overlap,
  so put the slot of plugs set into walls (panes, doors) before the wall's slot.
- Derive a minimum feature in model units from the scale (`0.8 mm / mm_per_unit`) and floor every
  rail, slot, mullion, inset depth and roof slab at it; sink paving into the ground so a top inlay
  is several layers deep.
- `--check` runs `golem.printcheck` on those STLs for each nozzle in golem's config: side and
  sloped faces are judged by the width a layer sees there against the nozzle, faces pointing up
  or down against the layer height. Red will not print, amber is a single line. It writes
  `<file>.check-n<nozzle>.glb` (a viewer overlay) and `<file>.checks.json` with the flagged area
  per part, each face named after the nearest part of its own slot. Without STLs (a detail
  version) it builds the same per-slot solids from the GLB. `python -m golem.printcheck <name>.glb
  --where [part ...]` says where each part's flagged faces are: thickness, which way they face and
  their extent in model units, which is usually enough to name the cause (a slab shaving a trim,
  a pocket leaving a skin, a gap between stones). A thin face whose outside is another slot's solid is
  counted as a color seam, not red: the slicer merges that sliver into its neighbour, so red is only
  what would fail to print.
- `--check` also runs `golem.swaps`: per layer, the filaments it needs and the swaps that costs on
  one nozzle and on the configured `Extruders`. Slots naming the same spool in the print palette
  are one filament; a spool's `"nozzle": 2` loads it on the second extruder. It ranks the parts
  that are the only piece of their filament on a busy layer, which are the ones to recolor or
  drop to save swaps, and writes `<file>.swaps.json`.
- `--check` also runs `golem.overhang`, the support check: faces steeper than 45 degrees from
  vertical with air under them (overhang), and flat ceilings wider than a 10 mm bridge (ceiling),
  judged on the print solids in one-millimetre pieces so a face half on a support and half over air
  splits correctly. A face resting on any slot's solid is a contact, and a strip narrower than two
  lines prints as a droop, so neither is flagged. It writes `<file>.overhangs.json` (parts ranked
  by area) and `<stem>.overhang.glb` for the viewer's Supports overlay. `python -m golem.overhang
  <name>.glb --angle 50 --bridge 6` changes the limits. The usual fixes keep the stylized look:
  flare a canopy from its trunk at a steep angle, taper a tree tier in underneath, end a roof flush
  at the gable wall, fill under a deck or porch with a recessed block, add a beam that halves a wide
  soffit, and turn floating treads or rails into solid stepped blocks and cheek walls.
- Text: `wrap_text(text, center, radius, theta, z, size, depth, embed)` wraps glyphs round a
  vertical cylinder. A positive `depth` stands proud; for inset lettering give a negative `depth`
  and subtract the same text with a positive `depth` from the drum as its pocket.
- Ornaments: `golem.ornament.add_hanger(sc, mm_per_unit)` before `finish()` finds the center of
  mass of the per-slot solids and stands a post and eyelet on the topmost surface straight above
  it, so the piece hangs level. `python -m golem.ornament <name>.glb` reports the center.

Levels of detail live beside the model as `<name>.lod-<label>.glb`, listed in
`<name>.lods.json`, and the viewer's LoD picker switches between them while comments stay on
the full model.

- A hand-made level: rerun the script with `--variant <label>` (for example with
  `--param detail=0`). `--print` with it writes that level's STLs.
- An optimized level: `python -m golem.lod <name>.glb --tol 0.02 0.08 --min-size 0.3` writes one
  variant per tolerance and runs the print and swap checks on each. It merges near-coplanar faces per watertight body and drops bodies
  under the size; `--keep` lists name prefixes the cull never drops (windows, trim and doors by
  default). `--list` shows the registry and `--remove <label>` deletes one.
- A mix: `<name>.lodmix.json` maps a part, a group or `*` to a variant label (`""` is full), the
  most specific entry winning, and `python -m golem.lod <name>.glb --mix` composes it into the
  `mix` variant. Variants keep part names, so detail can be chosen per piece: keep windows crisp
  and simplify trees. The viewer's outliner edits the file through a level tag on each row.
- `python -m golem.swaps <name>.glb --suggest [N]` ranks recolors by the swaps and nozzle switches
  they save: each part family (its numbered instances together) tried in each other filament. It is
  a list of options, not a plan: a recolor that saves the most may change how the model reads.
- To cut swaps, look at `<file>.swaps.json` `sets`: a filament present on many layers only for a
  few small parts is the cheapest to remove. A slot can keep its on-screen color and print in an
  existing spool by naming that spool in the print palette (chimneys in brick, printed black).

The viewer (`~/.golem/viewer`, Vite with React Three Fiber) is split into `ui.jsx` (the shared
sidebar blocks: Panel, Section, Row, Seg, Pills, Stats, Level, and the `usePolled` hook),
`stage.jsx` (what is drawn in 3D), `panels.jsx` (each panel built only from those blocks) and
`App.jsx` (state and layout). A new sidebar feature is a Section of Rows, not new markup. Every
Section collapses and passes a `summary`: the one line its heading shows while closed, so a
collapsed section still says where things stand. The Outliner's Versions list is the base detail
level, and a part's level tag overrides it. It serves the models folder and
reloads a GLB whenever it changes. Start it through the desktop app's preview with a launch
entry that runs `npm --prefix ~/.golem/viewer run dev` with `GOLEM_MODELS` set to the models
folder, port 3940, and open `http://localhost:3940/?f=<path from the models folder>`.

- Clicking the model pins a numbered note to that point. Notes are saved in
  `<name>.comments.json` beside the GLB, with a screenshot of each under `_out/notes/`. Work them
  through `golem review`, not by editing the file.
- The ruler (key `r`) draws the bounding box with its sizes in the model unit, and in mm when the
  scene has a physical scale. The 3D printing panel shows the printer from golem's config, the
  printed size, the detail versions, the can't-print overlay (key `k`) and the swap bands (key
  `s`). Picking a version with no current check runs both checks in the background.
- From the browser tools, `golem.view("iso" | "front" | "south" | "back" | "north" | "top" |
  "low")`, `golem.look(eye, target)` in model coordinates, `golem.palette(label)`,
  `golem.ruler(on)`, `golem.overlay(on)`, `golem.bands(on)`, `golem.frame(part)`, `golem.lod(label)` and `await golem.snap(name)` (saves a
  PNG under `_out/snaps/` and returns the path) drive the camera and take pictures to send.
  The page only draws while the browser pane is visible, so show the pane first. URL flags
  `ruler=1`, `check=1` and `palette=<label>` open with those on.

## Install and keep current

Everything machine-side lives in golem's home, `~/.golem` (or `$GOLEM_HOME`):

- `venv/`: the one Python for every model script and project tool. Run them with
  `~/.golem/venv/bin/python`; never build a second venv for one project.
- `lib/golem/`: the helper package (`golem.part`, `golem.scene`, `golem.lod`, `golem.printcheck`, `golem.swaps`, `golem.overhang`, `golem.ornament`, `golem.cadkit`, `golem.meshcheck`,
  `golem.fcparam`), on the venv's path, copied from this skill's `kit/golem/`.
- `viewer/`: the review viewer, copied from `kit/viewer/` with its packages installed in place.
- `config.md`: machine values (models folder, projects folder, Blender and Studio paths,
  viewer port, and for printing the printer, its nozzles and the usual layer height). Written
  once from `kit/config.template.md`, then the person's. When a line is still a placeholder and
  the task needs it, ask once and write it in.

```bash
sh kit/setup.sh
```

Builds or repairs all of it. Packages download only when `kit/requirements.txt` changed; a venv
on other pins is moved to `venv.old`, never deleted. `--check` reports without changing
anything. The plugin's session hook runs `--quick`, which copies newer helpers in after a
plugin update and prints one line when the pins changed or golem is not installed yet: run the
full setup then, in the background, since it downloads about a gigabyte the first time.

**The pins move together.** build123d 0.12 and CadQuery 2.8 share the OCP 7.9 kernel; build123d
0.13 and later need OCP 8, which CadQuery cannot load, and the failure is an ImportError deep in
CadQuery (`TColgp_HArray1OfPnt`). Do not upgrade build123d alone.

## Write parts with a manifest

Start from `templates/part.py`: a cq-gridfinity bin cut with build123d, which shows the whole
pattern.

```python
from golem.part import params, emit, to_build123d
P = params(width=20.0, holes=3)          # --param width=24 on the command line overrides
emit(shape, "clip_20", P)                # STL, STEP and clip_20.cad.json in --out
```

- `params()` refuses unknown names, so a typo fails instead of building the default.
- `emit()` takes a build123d shape or a CadQuery workplane, prints validity, volume and size,
  and records a regen command so the part can be rebuilt from anywhere.
- It also counts non-manifold edges (`stats.bad_edges`) and warns when there are any. A solid
  can be `is_valid` and still mesh with them: two cutters whose faces are coincident or tangent
  (a box and a cylinder making a round-bottomed slot) leave edges shared by four or six
  triangles. Build such a cutter as one 2D profile and extrude it, as the template does.
- A file another tool made gets a manifest with `part.py record`, including a regen command
  for tools that take names rather than params:

```bash
~/.golem/venv/bin/python -m golem.part record exports/bin_1x2x7.stl --kind cadquery --source tools/make_bins.py --regen "{python} tools/make_bins.py {out} bin_1x2x7"
```

Run `record` from the folder the regen command expects; the manifest keeps that folder as `cwd`.

## Prove a rebuild matches

Before replacing a part made another way (a new venv, a port, a refactor), rebuild it into a
scratch folder and compare:

```bash
python3 -I kit/golem/meshcheck.py <old.stl> <new.stl>
```

It compares signed volume and bounding box and exits 1 on a mismatch. Never rebuild into the
folder that holds the printed deliverables.

## Edit params in Blender

An STL imported with its manifest shows each param as a `cad_<name>` custom property on the
object. Change one, then run the Blender round trip's `regen_cad.py`: it reruns the generator
and swaps the mesh, keeping placement, materials and modifiers. Exported STLs carry their
manifest back out with the edited params.

## Report back

What was made (file paths), its manifest params, the match check when something was rebuilt,
and the slicer's time and grams per plate. Name anything left at a default the person may want
to choose.
