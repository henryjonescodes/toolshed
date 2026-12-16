"""A stylized multi-color model with the scene kit: a cottage on a disc of lawn.

Units are model units (metres here), Z up. Run beside the script:
  ~/.golem/venv/bin/python scene.py                # GLB + scene.json, the viewer reloads it
  ~/.golem/venv/bin/python scene.py --png          # quick renders to look at
  ~/.golem/venv/bin/python scene.py --print        # one STL per filament, in mm at 1:scale
  ~/.golem/venv/bin/python scene.py --blend        # a .blend for review in Blender
"""
from golem.part import params
from golem.scene import Scene, Wall, ball, box, cyl, frame2d, holes_row, hull

P = params(scale=100, min_mm=0.8)          # print at 1:scale; min_mm is the thinnest printable feature
MINF = P["min_mm"] * P["scale"] / 1000.0   # that feature in model units

# palette order is print priority: an earlier slot wins where bodies overlap
sc = Scene("cottage", {"white": "#f3f1ea", "gray": "#62666e", "green": "#5c9a46", "brown": "#8a5a3c"})

sc.add("ground/disc", cyl(0, 0, -0.5, 0, 7, sections=96), "green")
sc.add("house/walls", hull([(x, y, z) for x in (-2, 2) for y in (-1.5, 1.5) for z in (0, 2.6)]
                           + [(-2, 0, 4.2), (2, 0, 4.2)]), "white")
for side in (-1, 1):  # two roof slabs, ridge along x
    ye = side * 1.9
    sc.add("house/roof", hull([(x, y, z) for x in (-2.3, 2.3) for y, z in ((ye, 2.35), (0, 4.4), (ye, 2.15), (0, 4.2))]), "gray")

front = Wall((2, -1.5), (2, 1.5))   # walking a footprint counterclockwise puts the normal outside
sc.add("house/door", front.rect(1.1, 1.9, 0, 2.0, -0.05, 0.05), "brown")
sc.add("house/window", front.rect(0.2, 0.8, 1.0, 1.8, -0.05, 0.04), "gray")
sc.add("trim/window", front.panel(frame2d(0.1, 0.9, 0.9, 1.9, max(0.1, MINF)), -0.02, 0.08), "white")
rail = holes_row(0, 0.1, 3, 0.9, 2.1 * MINF, MINF)          # balusters stay printable at any scale
sc.add("porch/rail", Wall((3.2, -1.5), (3.2, 1.5)).panel(rail, -MINF / 2, MINF / 2), "white")
sc.add("porch/deck", box(2, -1.5, 0, 3.3, 1.5, 0.12), "gray")

sc.add("trees/trunk", cyl(-4, 3, 0, 2.2, 0.25, 10), "brown")
sc.add("trees/canopy", [ball(-4, 3, 2.8, 1.3, squash=0.85), ball(-3.4, 3.4, 2.4, 0.9)], "green")

sc.finish(mm_per_unit=1000.0 / P["scale"], views=("iso", "front"))
