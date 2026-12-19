# Gridfinity in golem

Bins come from Gridfinity Extended through `golem.gridfinity.cup` (below): every standard feature
is a switch, and the viewer can flip them. `cq-gridfinity`, a CadQuery library in golem's venv,
makes the baseplates, the trays and any bin that needs build123d features cut into it, since
CadQuery and build123d share one kernel: `part.to_build123d(box.render())` turns its result into a
build123d solid in memory.

## Facts about cq-gridfinity

## Facts about the library

- `GridfinityBox(length_u, width_u, height_u, **kwargs)` takes grid units: 42 mm per unit
  across, 7 mm per height unit. Any attribute is a keyword: `lite_style`, `wall_th`, `labels`,
  `scoops`, `no_lip`, `holes`, `solid`, `length_div`, `width_div`, `fillet_interior` (list them
  with `vars(GridfinityBox(1, 1, 3))`). `.render()` returns a CadQuery workplane;
  `cq.exporters.export(shape, path, tolerance=0.05, angularTolerance=0.1)` writes the STL.
- With `lite_style=True` the base is hollow and the floor sits at about 0.75 mm. A standard
  bin's solid floor tops out at 7.0 mm. Anything built inside a lite bin must start from the
  lite floor, or it floats over the hollow base.
- Outer size is one unit minus 0.5 mm per side gap: a 1 x 4 bin measures about 41.5 x 167.5 mm.
  Check with the shape's `BoundingBox()` after building.

## Lighter bins

A light floor (Gridfinity Extended's efficient floor, `floor=light`) uses far less filament, and
the saving grows with the footprint: a 3x5x7 box sliced 2 h 23 min and 93 g light against about
3 h 12 min and 147 g standard (0.4 mm nozzle, 0.2 mm layers), scoop kept on both. With
cq-gridfinity, `light_bin` gives a hollow base and 0.8 mm walls. The trade: a hollow base is less
rigid under a sliding
load. Which bins can be light is the person's call; ask, and record the answer with the
project rather than here.

## Inserts and decks inside a bin

A deck at a set height with holes in it (tool holders, bit holders) is a block added inside
the bin from the deck down to a roof, over an empty cavity:

- The roof is a bridge over the cavity. Keep spans near 10 mm with ribs down to the floor, or
  give the roof a 45 degree underside. A 20 mm span with one center rib sagged along the rib
  in a real print.
- Make the block reach the walls. Inset it about 0.3 mm into the wall and fillet its vertical
  edges to the wall's inner radius, or the slicer reports a floating cantilever over the gap.
- Probe the result before slicing: section the solid at a few heights, or ray-cast down
  through the roof and ribs, and confirm each lands on the floor or a wall.

## Labels

A label strip that sits in a pocket on the bin prints faster as its own plate: base in one
color, raised text in another, and the bin itself one color with no swaps. Two rows of labels
fit one strip with each line offset from the center. Small text in a regular weight can slice
to nothing; a heavy face at 4.5 mm or more prints.

## golem.gridfinity

Bins come from Gridfinity Extended (github.com/ostat/gridfinity_extended_openscad), run through
OpenSCAD by `golem.gfe` with the commit `setup.sh` pins. It is the most complete maintained
generator: the standard base, the stacking lip, compartment walls, the finger scoop, an efficient
floor, magnet holes and a label shelf with a socket for the common printed-label systems, each a
switch. Results are cached by their parameters, so a repeat build takes no time. A 7u bin is
52.74 mm tall, the same as the cq-gridfinity bins printed before it (52.8).

- `cup(L, W, H, rows=None, tag="", **switches)`: a bin. `rows` as above, or None for one open
  compartment. Rows that all split into the same equal columns are Gridfinity Extended's own walls;
  rows that differ get walls from golem at its 1.2 mm thickness and height, kept out of the label
  socket. Returns a `Bin` whose `shape` is a trimesh and whose `pocket` says where the label seats.
- Switches (`golem.gfe.SWITCHES`): `label` cullenect, pred, gflabel or none; `scoop` on or off;
  `lip` normal, reduced, minimum or none; `floor` standard or light; `magnets` off or on. Any other
  name passes straight through as a Gridfinity Extended parameter (`wall_thickness=1.6`).
- Labels stay Cullenect v2: its 0.2 mm ribs snap into grooves on the label, which a Pred socket
  does not have (a Pred label only rests in its recess). The socket's position is read from the
  rendered bin, so the label sits where Gridfinity Extended cut it.
- `box(L, W, H, **switches)`: a plain open bin, no label, scoop on. `compartment_bin(L, W, H, rows,
  rail, tag)` is `cup` with a label (`rail="back"`) or without (`rail=None`).
- A light floor keeps its scoop. On a 3x5x7: about 3 h 12 min and 147 g standard, 2 h 23 min and
  93 g light, at 0.2 mm on an X2D.
- `emit_cup(bin, name, out, label_out)`: the bin and its label base and text through
  `golem.part.emit`, with the switches recorded. The viewer shows them as dropdowns, and Rebuild
  reruns `golem gridfinity cup` with the new values.
- `label_strip(bin)`: one two-color label per bin, returned as build123d `(base, text)`. The
  body is gflabel's own Cullenect v2 geometry (11 mm tall, 1.2 mm thick, the grid length minus
  6 mm long), so the fit comes from the reference design rather than from here. The art is
  inlaid 0.4 mm in the face: the bin's `tag` knocked out of a dark tab, rules on the compartment
  walls, and each cell's value large, with `#nut` and `#washer` drawn as icons. Two rows print as
  two lines, the back row on top. Print face up, base in one filament and text in the other.
- `preview(name, placed, out, plates)`: a GLB for the viewer with bins, seated labels and
  baseplates, plus part roles in the scene extras. The viewer's outliner reads them into
  a Gridfinity section: show or hide baseplates, bins and labels, and lift stacked bins apart.
  Baseplates start hidden, since they are usually already in the drawer.
- On cq-gridfinity, pulled in from a drawer project: `light_bin`, `stack_tray`, `split_tray`,
  `handle_bin`, `tailed_baseplate`, `back_lip`, `corner_bar`, `flush_height`.
- Command line: `~/.golem/bin/golem gridfinity cup 2x2x7 --name m3 --param rows="6,8,12/16,#nut,#washer" --param tag=M3`.
  Rows run front to back split by `/`, cells by `,`. A cell's width weight goes after `:` and a
  row's depth weight after `;`, so `rows="a,b:2;0.5/c"` is a shallow front row whose second cell
  is twice as wide, behind it one full compartment. Rows of different depths get their walls from
  golem, so Gridfinity Extended's scoop stays only at the front.
  Rows are split by `/`, cells by `,`, and a weight follows `:` (`7x22:1.5`).

gflabel (pinned in golem's requirements) also makes complete Cullenect, Pred and Modern labels
from the command line, with nut, washer, bolt and magnet symbols, when its own text style is
wanted: `gflabel cullenect -w 2 --style embedded "{nut}M3"`.

Slice the labels with `wall_generator=arachne` and `initial_layer_line_width=0.42`, or thin
strokes print as dots.

Another gridfinity library, microfinity on PyPI, is a fork of cq-gridfinity. It is not pinned
here, since its CadQuery pin may not match the shared OCP kernel.
