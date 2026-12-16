"""Open a parametric FCStd, change spreadsheet cells by alias, recompute, report the result.

Run with FreeCAD's interpreter. Arguments after --pass reach the script and are not opened as
documents:
    freecadcmd freecad_param_check.py --pass model.FCStd height_units=5 wall=2

Prints volume and bounding box of every PartDesign body before and after, plus any object left
in an error state. Never saves the file.
"""

import sys

import FreeCAD as App

args = sys.argv[sys.argv.index("--pass") + 1 :] if "--pass" in sys.argv else []
paths = [a for a in args if a.lower().endswith(".fcstd")]
changes = [a.split("=", 1) for a in args if "=" in a]
if len(paths) != 1:
    print("usage: freecadcmd freecad_param_check.py --pass <file.FCStd> alias=value ...")
    sys.exit(1)

doc = App.openDocument(paths[0])
sheets = [o for o in doc.Objects if o.TypeId == "Spreadsheet::Sheet"]
bodies = [o for o in doc.Objects if o.TypeId == "PartDesign::Body"]


def report(label):
    doc.recompute()
    bad = [f"{o.Name}:{','.join(o.State)}" for o in doc.Objects if "Invalid" in o.State or "Error" in o.State]
    print(f"[{label}] errors={bad}")
    for body in bodies:
        s = body.Shape
        bb = s.BoundBox
        print(
            f"[{label}] {body.Name} valid={s.isValid()} solids={len(s.Solids)} "
            f"volume_mm3={s.Volume:.3f} size=({bb.XLength:.3f}, {bb.YLength:.3f}, {bb.ZLength:.3f})"
        )


report("before")
for alias, value in changes:
    sheet = next((s for s in sheets if s.getCellFromAlias(alias)), None)
    if sheet is None:
        print(f"no cell with alias {alias}")
        sys.exit(1)
    sheet.set(sheet.getCellFromAlias(alias), value)
    print(f"set {sheet.Name}.{alias} = {value}")
report("after")
App.closeDocument(doc.Name)
