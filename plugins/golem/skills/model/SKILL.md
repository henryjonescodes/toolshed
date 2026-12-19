---
name: model
description: "Make a 3D model as code and put it in the golem viewer for notes: precise functional parts in build123d (fits, holes, brackets, clips), gridfinity bins and baseplates, stylized multicolor scenes and dioramas, and parametric FreeCAD files whose dimensions the person can edit. Not for sculpted or artistic mesh work (Blender) or for slicing and the printer (Bambu). Triggers on: '/model', 'model a part', 'make me a part', 'design a bracket', 'build123d', 'cad script', 'make a bin', 'gridfinity bin for', 'model my house', 'diorama', 'multicolor model', 'change the dimensions of the part', 'export a step', 'make it printable', 'make it editable in freecad', 'parametric freecad', 'port this to build123d'."
---

# Model

A model is a Python script. Running it writes the printable files and puts the model in the golem viewer, where the person looks, measures, changes parameters and pins notes. The person usually does not read code, so the viewer is how they review the work. The golem skill owns the viewer and the note loop.

## Pick the kind

| The model | Start from | Read |
|---|---|---|
| A precise part: fits, holes, a bracket | `templates/part.py` | below |
| A part that extends a gridfinity bin | `templates/notched_bin.py` | `references/gridfinity.md` |
| Gridfinity bins, labels, baseplates | `~/.golem/bin/golem gridfinity cup 2x2x7 --name m3 --param rows="M3,M4/nuts,washers"` | `references/gridfinity.md` |
| A house, a diorama, a figure from simple forms in a few colors | `templates/scene.py` | `references/scene.md` |
| A part the person will edit by hand in FreeCAD | `templates/freecad.py` | `references/freecad.md` |
| A STEP, STL or 3MF from somewhere else | `~/.golem/bin/golem show <file>` | |

Run model scripts with `~/.golem/venv/bin/python <script>`. The models folder is the Models line of `~/.golem/config.md`; its `README.md` says where scripts and exports go, so read it before writing files there.
Where it says nothing, keep a part's script in its own folder and let generated files land in
`build/` beside it.

## build123d parts

Every dimension is a parameter in millimetres, declared with `params()`; the viewer shows them as fields the person can change and rebuild. The script ends with `emit()`, which writes STL, STEP, the viewer model and the manifest, and prints validity, volume and size.

```python
from golem.part import emit, params
P = params(width=40.0, lip_h=3.0)          # --param width=44 overrides
emit(part, "clip", P, features={"lip": (lip_solid, ["lip_h"])})
```

**Name the features.** `features` takes the solids that made a region (added or cut) with the params that shape it. A note pinned there then says `lip` and `lip_h` rather than a bare face, and the person can highlight the feature from the viewer's list. Faces are already described without it (`hole ⌀4 along Z`, `top face at z 11`).

After every change, run the script, compare the printed size with what was asked, and look at the viewer before saying it changed.

`golem.cadkit` has `rounded_section(z, w, d, r)` and `stepped_loft(profile)` for stepped, rounded profiles. Add a helper to the golem skill's `kit/golem/cadkit.py` when a shape repeats across models.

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
- Gridfinity bins from Gridfinity Extended, with switches the viewer can flip: `references/gridfinity.md`.
- Slicer work (plates, filaments, slicing) is a separate job. Hand over the exported file path.
