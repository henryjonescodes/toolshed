---
name: blender-bambu-bridge
description: "Round-trip 3D printing work between Blender and Bambu Studio: turn a Studio 3MF, a multi-part model or CAD STLs into an editable Blender file (one material per filament in the project's colors, a collection per plate, an empty per Studio object with its parts as children, the bed and build volume as reference, every Studio setting and generator record kept as custom properties, millimetre units), and export the edited scene back to a sliceable Studio project and STLs without dropping objects. Also adds quick test pieces: a height band cut from a multicolor model, and a font tile for inlaid text. Triggers on: '/blender-bambu-bridge', 'open it in blender', 'send this to blender', 'preview in blender', 'I want to edit it in blender', 'bring my blender changes back', 'export from blender to bambu', 'blender to 3mf', 'make a test band', 'font tester', 'test the text inlay'."
---

# Blender and Bambu Studio round trip

Blender is the editing surface; Studio is the slicer. `to_blender.py` builds a .blend that
carries everything needed to rebuild the Studio project, and `from_blender.py` rebuilds it,
including whatever was changed or added in Blender. Settings never pass through Blender: they
come from a Studio-saved 3MF used as the template, so slicing behaves as it did before.

Scripts are in `scripts/`. Blender runs them headless:

```bash
<blender> --background --factory-startup --python scripts/to_blender.py -- <out.blend> <inputs...> [--template <studio.3mf>] [--no-bed]
<blender> --background <file.blend> --python scripts/from_blender.py -- <out.3mf> [--stl-dir <dir>] [--default-filament N] [--skip-hidden] [--report <json>]
```

On a Mac `<blender>` is `/Applications/Blender.app/Contents/MacOS/Blender`. Use absolute paths
for every file. `from_blender.py` also runs from Blender's Text Editor with no arguments and
writes `<blend name>_bambu.3mf` beside the .blend. Slice and read the result with the
command-line Bambu skill.

## Inputs

- **A 3MF**: a Studio project (plates, objects, parts, filaments, settings and painted faces
  come across) or a plain 3MF of meshes. The first Studio project becomes the template.
- **An STL**, optionally placed: `part.stl::plate=2,x=60,y=60,filament=4,name=bin`. A sidecar
  `<stem>.cad.json` beside it records where it came from, and is stored on the object:

  ```json
  {"manifest": 1, "name": "clip", "kind": "build123d", "source": "/abs/models/clip.py",
   "params": {"width": 20.0}, "regen": ["{python}", "/abs/models/clip.py", "--out", "{out}", "{params}"],
   "filament": 4, "plate": 1}
  ```

  This is the part manifest golem's `golem.part` writes. The whole manifest lands on the
  object as `bambu_cad`, and each param as its own `cad_<name>` custom property. With STLs only, pass `--template` so the filaments and bed are real.

## What the Blender file holds

| Thing | In Blender |
|---|---|
| Plate N | Collection "Plate N"; objects on no plate go in "Outside" |
| Studio object | An empty at its plate position, `bambu_object_id`, `bambu_meta` (per-object settings as JSON), `bambu_source`, `bambu_cad` |
| Part | A mesh child, `bambu_part_name`, `bambu_filament`, `bambu_subtype` (modifier and negative parts show as wire), `bambu_part_index`, `bambu_meta` |
| Filament slot | Material "F<slot> <type> <colour>" with `bambu_filament`, colored from the project |
| Painted faces | Face attribute `bambu_paint` indexing `bambu_paint_table` on the part |
| Bed | "Bambu bed" collection: bed outline, build volume, plate label; never exported |
| Project | Scene properties: `bambu_template`, `bambu_bed`, `bambu_height`, `bambu_printer`, `bambu_plates`, `bambu_filaments`, `bambu_plate_cols` |

Plates sit where Studio puts them, a bed width and a fifth apart, so a position read in
Blender is the position Studio uses. Units are millimetres, one Blender unit per mm.

## Editing rules that export understands

- **Add a part to an object:** parent a mesh, curve or text object to the object's empty.
  **Add an object:** put a mesh in a "Plate N" collection, alone or with children.
- **Choose its filament** by giving it an F material, or setting `bambu_filament` on it or on
  its top object. `--default-filament` covers the rest. Export stops, naming each object, if a
  part has no filament, rather than guessing.
- **Modifiers are applied on export**, on a copy; the scene is not changed.
- **To keep something out**, set `bambu_export` to false or put it in a collection with
  `bambu_reference`. Hidden objects are exported unless `--skip-hidden`, and the report says
  which were hidden.
- Every object in the file is in the export report, exported (with its object, part,
  filament, plate and where each came from) or skipped with the reason.

## Regenerate a part from edited params

Change a `cad_<name>` property in the object's Custom Properties, then:

```bash
<blender> --background <file.blend> --python scripts/regen_cad.py -- [--object NAME] [--all] --save <file.blend>
```

or run `regen_cad.py` from the Text Editor in an open file. It reruns the manifest's regen
command with the new params in a temporary folder and swaps only the mesh data, so position,
plate, materials, modifiers and other properties stay. Objects whose params did not change are
skipped, a failing generator is reported with its error and leaves the old mesh, and the
manifest on the object is updated. `from_blender.py --stl-dir` then writes each STL with its
manifest beside it: params as edited, plus the modifiers applied on top in Blender.

## Traps this handles, and why

- **Overlapping parts: the later part wins in Studio.** A green forest laid over white
  terrain prints green only if it comes after the terrain. Blender lists objects by name,
  which silently reorders them and changes the colors of the print. Export sorts parts by
  `bambu_part_index` and puts new parts last.
- **Studio prints a one-filament object with the object's filament, ignoring its part's.**
  The writer sets the object's filament from its parts when they agree.
- **Blender drops materials with no users when it saves**, so filament slots nothing uses yet
  would vanish and could not be assigned later. The importer marks them fake-user.
- **A second filament adds a prime tower** at the template's position, and the slice fails
  if a part sits there. Move the part, or the tower with the command-line skill's settings copy.
- **A large project zip must be read in one pass**; reopening entries can fail with
  "Bad magic number". `studio3mf.py` reads every entry once.

## Traps in editing CAD meshes

- **Bevel with Clamp Overlap (the default) does almost nothing to a CAD mesh.** Tessellation
  leaves thin triangles along every edge, and the clamp shrinks the bevel to fit them: a 0.4 mm
  bevel on a bin removed 0.00 mm3 with the clamp on and 44 mm3 with it off. Prefer a fillet or
  chamfer param in the CAD source; if beveling in Blender, turn the clamp off and check the
  volume in the export.
- **Bevel can crash Blender on a non-manifold mesh** (edges shared by more than two
  triangles). The manifest's `stats.bad_edges` says whether the part is watertight; fix the CAD
  source rather than the mesh.
- **Regenerating replaces the mesh data**, so vertex-level edits on the body are lost on the
  next regen; modifiers, materials and placement survive. Put hand edits in modifiers or in a
  separate part when the params may still change.

## Test pieces

```bash
<blender> --background <file.blend> --python scripts/testpieces.py -- band <out.blend> --object <name> --box x0,y0,x1,y1 --z z0:z1 [--plate N] [--at x,y]
<blender> --background <file.blend> --python scripts/testpieces.py -- fonttile <out.blend> [--text "Mky J-C çae"] [--fonts a.ttf,b.ttf] [--sizes 3.2,4,5] [--base F] [--ink F] [--plate N] [--at x,y]
```

- **band** cuts a box from every part of one object, in that object's own coordinates, keeps
  z0 to z1 and sets it on the bed. Pick the band where the colors meet most and include the
  smallest features; it prints those exact layers in a fraction of the time of the full model.
- **fonttile** makes a flat tile with text inlaid flush into its underside in another
  filament, mirrored to read with the tile turned over: every font in every size, top to
  bottom. Use the characters at risk (accents, thin joins, small loops) rather than whole
  names, so the tile stays small. The first layer prints the ink, so a white brim around a
  dark tile is expected.
  Slice it with `wall_generator=arachne` and `initial_layer_line_width=0.42` (the command
  line skill's settings script sets both) and render the first layers top down before
  printing: with the classic wall generator, small text breaks into dots.

## The `studio3mf` module

`scripts/studio3mf.py` reads and writes Studio projects with the standard library, so plain
Python scripts can pack or inspect projects without Blender: `read(path)`, `write(path,
project, template)`, `read_stl`, `write_stl`, `plate_origin`. Run such scripts with
`python3 -I` and put `scripts/` on `sys.path` explicitly.

## Report back

What the Blender file holds (objects, parts, plates, filaments), and after export the report's
skipped list and any part whose filament came from the default. Then slice and give time and
grams per plate.
