# Parametric FreeCAD files

For when the person wants to edit dimensions by hand in FreeCAD. `fp.save()` also puts the model in the golem viewer, with its Params sheet as the viewer's editable parameters.

Run FreeCAD scripts with `/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd <script>`. FreeCAD's interpreter cannot import build123d and golem's venv cannot import FreeCAD, so a script is one or the other.

## Building one

Start from `templates/freecad.py`. `fcparam` does the repetitive parts:

- `make_params(doc, [(alias, value_or_formula, note), ...])` builds the `Params` sheet. Formulas
  start with `=` and use earlier aliases, for example `"=pitch * width_units - clearance"`.
- `rounded_rect_sketch(body, name, z, w, d, r)` makes a fully constrained, centred rounded
  rectangle whose named constraints (`width`, `depth`, `radius`) and height are bound to
  expressions such as `"Params.outer_w - 2 * Params.wall"`.
- `stepped_loft`, `pad`, `pocket` and `fillet` create PartDesign features with expression-bound
  lengths. `edges_at_z(feature, z, max_abs_xy)` picks edges by position for `fillet`.
- `report(doc)` recomputes and prints errors plus each body's volume and bounding box.

Mirror the build123d model feature for feature, then check both report the same volume. Then
prove edits work with the checker, which changes cells, recomputes and reports without saving:

`~/.golem/bin/golem freecad params <file.FCStd> height_units=5 wall=2`

What holds up and what does not, from testing a gridfinity bin:

- Pads, pockets, ruled lofts between expression-driven sketches, and spreadsheet formulas all
  recompute cleanly for any value that keeps the geometry valid.
- A fillet on edges picked by position (a cavity floor) survived height, width and depth
  changes, because the topology did not change. A change that adds or removes faces upstream
  can move it to other edges.
- An impossible value (a radius at or below zero, such as `fillet` smaller than `wall`) fails a
  sketch, and the body silently keeps its last good shape. Always read `errors=` in the report,
  and note the safe range of each cell in its note column.
- Repeated features (one base foot per grid cell, compartment dividers) need a count-driven
  pattern. PartDesign's patterns take expression counts, but this library does not wrap them
  yet, so multi-cell models currently get one stretched foot. Treat that as not done.
- Text, embossed labels and anything built from a mesh do not belong in FCStd; keep them in
  build123d or Blender.

## FreeCAD checks

A STEP opened in FreeCAD is a solid with no history; only an FCStd built by `fcparam` is
editable by parameter. To prove a STEP round-trips:

`~/.golem/bin/golem freecad check <file.step>`

Volume should match build123d's printed volume to about 0.01 percent.

If `freecadcmd` exits with code 137 and prints nothing, macOS is blocking a freshly downloaded
FreeCAD; see the install notes below.

## Installing FreeCAD

```bash
brew install --cask freecad
```

A freshly downloaded FreeCAD is quarantined. Until the app has been opened once from Finder and
the macOS "downloaded from the internet" prompt has been accepted, macOS kills both
`freecadcmd` and the app binary when run from a shell, with exit code 137 and no message. The
system log shows `Security policy would not allow process`. Ask the person to open FreeCAD once
and accept the prompt; do not strip the quarantine attribute for them.
