# The scene kit: stylized multicolor models

For a model assembled from many simple parts, a Python script with the scene kit iterates far
faster than Blender scripting: a rebuild takes under a second and the viewer reloads it. Start
from this skill's `templates/scene.py`.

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
  version) it builds the same per-slot solids from the GLB. `golem check <name>.glb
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
  by area) and `<stem>.overhang.glb` for the viewer's Supports overlay. `golem supports
  <name>.glb --angle 50 --bridge 6` changes the limits. The usual fixes keep the stylized look:
  flare a canopy from its trunk at a steep angle, taper a tree tier in underneath, end a roof flush
  at the gable wall, fill under a deck or porch with a recessed block, add a beam that halves a wide
  soffit, and turn floating treads or rails into solid stepped blocks and cheek walls.
- Text: `wrap_text(text, center, radius, theta, z, size, depth, embed)` wraps glyphs round a
  vertical cylinder. A positive `depth` stands proud; for inset lettering give a negative `depth`
  and subtract the same text with a positive `depth` from the drum as its pocket.
- Ornaments: `golem.ornament.add_hanger(sc, mm_per_unit)` before `finish()` finds the center of
  mass of the per-slot solids and stands a post and eyelet on the topmost surface straight above
  it, so the piece hangs level. `~/.golem/venv/bin/python -m golem.ornament <name>.glb` reports the center.

Levels of detail live beside the model as `<name>.lod-<label>.glb`, listed in
`<name>.lods.json`, and the viewer's LoD picker switches between them while comments stay on
the full model.

- A hand-made level: rerun the script with `--variant <label>` (for example with
  `--param detail=0`). `--print` with it writes that level's STLs.
- An optimized level: `golem lod <name>.glb --tol 0.02 0.08 --min-size 0.3` writes one
  variant per tolerance and runs the print and swap checks on each. It merges near-coplanar faces per watertight body and drops bodies
  under the size; `--keep` lists name prefixes the cull never drops (windows, trim and doors by
  default). `--list` shows the registry and `--remove <label>` deletes one.
- A mix: `<name>.lodmix.json` maps a part, a group or `*` to a variant label (`""` is full), the
  most specific entry winning, and `golem lod <name>.glb --mix` composes it into the
  `mix` variant. Variants keep part names, so detail can be chosen per piece: keep windows crisp
  and simplify trees. The viewer's outliner edits the file through a level tag on each row.
- `golem swaps <name>.glb --suggest [N]` ranks recolors by the swaps and nozzle switches
  they save: each part family (its numbered instances together) tried in each other filament. It is
  a list of options, not a plan: a recolor that saves the most may change how the model reads.
- To cut swaps, look at `<file>.swaps.json` `sets`: a filament present on many layers only for a
  few small parts is the cheapest to remove. A slot can keep its on-screen color and print in an
  existing spool by naming that spool in the print palette (chimneys in brick, printed black).
