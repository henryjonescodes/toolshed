---
name: code-cad
description: "Model functional 3D-printable parts as code: build123d Python scripts shown live in the standalone OCP viewer inside the desktop app's browser pane and exported as STEP and STL, plus parametric FreeCAD files (FCStd) whose features follow a Params spreadsheet so the person can edit dimensions in FreeCAD. Ships helper libraries for both, templates, and headless FreeCAD checkers for STEP round-trips and parameter edits. Not for organic or artistic mesh work (Blender) or for driving the slicer. Triggers on: '/code-cad', 'model a part', 'make a bin', 'build123d', 'cad script', 'show it in the viewer', 'open the cad viewer', 'export a step', 'make it printable', 'change the dimensions of the part', 'open it in freecad', 'make it editable in freecad', 'parametric freecad', 'port this to build123d'."
---

# Code CAD with build123d and FreeCAD

Parts are Python scripts. The build123d script is the source of truth: it exports a STEP and an
STL and shows the part in a live viewer. When the person wants to tweak dimensions themselves, a
second script builds a parametric FreeCAD file whose features read a `Params` spreadsheet. The
person usually does not read code, so the viewer, the printed volume and bounding box, and the
spreadsheet are how they review the work.

Neither build123d nor the OCP viewer ships a first-party agent skill. This one is written for
the setup below.

## Where things live

Everything machine-side is in golem's home, `~/.golem` (or `$GOLEM_HOME`), which the golem skill
installs and keeps current:

- `venv/` with build123d, CadQuery and cq-gridfinity on one kernel, `ocp_viewer` (standalone
  viewer) and `ocp_vscode` (editor extension side). Do not upgrade build123d on its own: 0.13
  and later need a kernel CadQuery cannot load.
- `lib/golem/`, the helper package, already on the venv's path: `golem.cadkit` (build123d
  helpers), `golem.part` (the part manifest: `params()` and `emit()`), `golem.meshcheck` and
  `golem.fcparam` (FreeCAD). A session start refreshes it from the installed plugin.
- `config.md` with the models folder, the viewer port and the app paths. If the models folder
  is still a placeholder, ask once and write it in.

The models folder holds the person's work. Its `README.md` says how it is laid out (where
scripts, exports and Studio projects go); read it before writing files there, and write
exports where it says rather than into a folder of your own choosing.
`references/setup.md` covers FreeCAD.

Run build123d scripts with `~/.golem/venv/bin/python <script>` and FreeCAD scripts with
`/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd <script>`. Never activate the venv in
a chained command. FreeCAD's interpreter cannot import build123d and the venv cannot import
FreeCAD, so a script is one or the other.

## Start the viewer and show it

1. Start it in the background, once per session:
   `~/.golem/venv/bin/python -m ocp_viewer --port 3939`.
   If the port is taken, a viewer is probably already running; open the page and check.
2. Open `http://localhost:3939` in the built-in browser pane (preview_start with that url), then
   bring the pane forward so the person sees it.
3. After each script run, take a screenshot of the pane to confirm the change, rather than
   describing the part from the code alone.

The standalone viewer moved out of `ocp_vscode` into `ocp_viewer`. `python -m ocp_vscode` now
only prints a pointer. Inside VS Code or Cursor with the OCP CAD Viewer extension, the import is
`from ocp_vscode import show` instead of `ocp_viewer`.

Stop only a viewer process this session started.

## build123d scripts

Start from `templates/part_template.py`. Every dimension is a named constant at the top, in
millimetres. `build()` returns the part and the script ends with `finish(part, name, exports_dir)`
from `golem.cadkit`, which exports STEP and STL, prints validity, volume and bounding box, and shows
the part if a viewer is running.

`golem.cadkit` also has `rounded_section(z, w, d, r)` and `stepped_loft(profile)` for stepped,
rounded profiles such as a gridfinity base. Add a helper to the golem skill's `kit/golem/cadkit.py` when a shape repeats across
models, rather than copying it between scripts.

After every change, run the script and compare the printed bounding box with what the person
asked for before showing them the part.

## Parametric FreeCAD files

Start from `templates/fcstd_template.py`. `fcparam` does the repetitive parts:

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

`freecadcmd scripts/freecad_param_check.py --pass <file.FCStd> height_units=5 wall=2`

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

## build123d pitfalls

- Prefer algebra mode (`part = a + b - c`, `Plane.XY.offset(z) * RectangleRounded(...)`) for
  generated code. It is easier to read in a diff than nested builder contexts.
- `RectangleRounded` needs a radius smaller than half the shorter side. An inner pocket's corner
  radius is the outer radius minus the wall, and must stay above zero.
- Fillets and chamfers fail most often on edges created by booleans. Apply them before the
  boolean when possible, select edges narrowly (`.edges().filter_by(Axis.Z)`, `group_by`), and
  check `part.is_valid` afterwards (a property, not a method).
- `export_stl` defaults to a fine tolerance. Raise `tolerance` for huge parts if the file is
  unreasonably large.
- Before guessing at an API, check the current docs with Context7 (library `/gumyr/build123d`).

## Printing notes

- Model at the final size in millimetres. The slicer reads STEP units as millimetres.
- Leave 0.2 to 0.3 mm of clearance per side for parts that must fit together, and say what was
  chosen.
- Keep the intended print face flat on the XY plane at Z = 0 so the slicer needs no reorienting.
- **A closed hollow under a flat roof is a bridge.** The slicer accepts a 20 mm span without a
  warning, and it can still sag mid-print and pile up into a tangle the nozzle drags through.
  Keep spans near 10 mm with ribs, or slope the underside of the roof at 45 degrees so it
  needs no bridge at all. Every rib and roof must reach a wall or the floor: a gap of even a
  millimetre leaves it floating, which the slicer flags as a floating cantilever.
- Text smaller than about 4 mm in a regular weight can slice to nothing. Use a heavy face
  (Arial Black, Verdana Bold) and check the slicer's grams for that part.
- End a script with the `emit(part, name, params)` from `golem.part` rather than a bare export: it
  writes the `.cad.json` part manifest beside the STL, so the part opens in Blender with its
  params and can be rebuilt from there.
- Gridfinity bins with cq-gridfinity, including lighter bins: `references/gridfinity.md`.
- Slicer work (plates, filaments, slicing) is a separate job. Hand over the exported file path.

## FreeCAD checks

A STEP opened in FreeCAD is a solid with no history; only an FCStd built by `fcparam` is
editable by parameter. To prove a STEP round-trips:

`freecadcmd scripts/freecad_check.py --pass <file.step>`

Volume should match build123d's printed volume to about 0.01 percent. `scripts/` is this skill's
folder. Pass file arguments after `--pass`, or FreeCAD also opens them as documents.

If `freecadcmd` exits with code 137 and prints nothing, macOS is blocking a freshly downloaded
FreeCAD; see `references/setup.md`.
