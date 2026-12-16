"""Open a STEP file in FreeCAD without the GUI and print its volume and bounding box.

Run with FreeCAD's command line interpreter:
    freecadcmd freecad_check.py --pass <file.step> [more.step ...]
"""

import sys

import Part

args = sys.argv[sys.argv.index("--pass") + 1 :] if "--pass" in sys.argv else sys.argv[1:]
paths = [a for a in args if a.lower().endswith((".step", ".stp"))]
if not paths:
    print("usage: freecadcmd freecad_check.py --pass <file.step>")
    sys.exit(1)

for path in paths:
    shape = Part.read(path)
    bb = shape.BoundBox
    print(f"file={path}")
    print(f"valid={shape.isValid()} solids={len(shape.Solids)}")
    print(f"volume_mm3={shape.Volume:.3f}")
    print(f"bbox_min=({bb.XMin:.3f}, {bb.YMin:.3f}, {bb.ZMin:.3f})")
    print(f"bbox_max=({bb.XMax:.3f}, {bb.YMax:.3f}, {bb.ZMax:.3f})")
