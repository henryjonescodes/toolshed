# Gridfinity bins with cq-gridfinity

`cq-gridfinity` is a CadQuery library. It runs in golem's venv, where
CadQuery and build123d share one kernel, so a bin can be finished with build123d features:
`part.to_build123d(box.render())` turns the CadQuery result into a build123d solid in memory.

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

A lite base plus 0.8 mm walls uses roughly a third less filament than the standard bin at the
same size. The trade: thinner walls flex more and a hollow base is less rigid under a sliding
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

The helpers in golem's kit, on top of cq-gridfinity. Each returns a CadQuery workplane.

- `compartment_bin(L, W, H, rows, rail, tag)`: rows run front to back, each a list of names or
  `(name, weight)` pairs that size the compartments. `rail="center"` puts a 14 mm label rail
  between two rows (45 degree sides, no supports), `rail="back"` a ledge on the back wall over one
  row. Rails stop 2 mm under the 7u line: a stacked bin's feet reach down to that line, so a
  rail any higher keeps the bin above from seating.
- The rail carries a Cullenect v2 label socket, cut the way Gridfinity Extended cuts it: a
  rounded pocket 11.3 mm tall and 1.5 mm deep, the bin's grid length minus 5.7 mm long, with a
  0.2 mm rib along each long edge that snaps into the label's side groove. Any Cullenect label
  fits, and the labels made here fit any Cullenect bin.
- `label_strip(bin)`: one two-color label per bin, returned as build123d `(base, text)`. The
  body is gflabel's own Cullenect v2 geometry (11 mm tall, 1.2 mm thick, the grid length minus
  6 mm long), so the fit comes from the reference design rather than from here. The art is
  inlaid 0.4 mm in the face: the bin's `tag` knocked out of a dark tab, rules on the compartment
  walls, and each cell's value large, with `#nut` and `#washer` drawn as icons. Print face up,
  base in one filament and text in the other.
- `preview(name, placed, out, plates)`: a GLB for the viewer with bins, seated labels and
  baseplates, plus part roles in the scene extras. The viewer's 3D printing panel reads them into
  a Gridfinity section: show or hide baseplates, bins and labels, and lift stacked bins apart.
  Baseplates start hidden, since they are usually already in the drawer.
- Pulled in from a drawer project: `light_bin`, `stack_tray`, `split_tray`, `handle_bin`,
  `tailed_baseplate`, `back_lip`, `corner_bar`, `flush_height`.
- Command line: `~/.golem/bin/golem gridfinity bin 2x2x7 --rows "16,#nut,#washer/6,8,12" --name m3`.

gflabel (pinned in golem's requirements) also makes complete Cullenect, Pred and Modern labels
from the command line, with nut, washer, bolt and magnet symbols, when its own text style is
wanted: `gflabel cullenect -w 2 --style embedded "{nut}M3"`.

Slice the labels with `wall_generator=arachne` and `initial_layer_line_width=0.42`, or thin
strokes print as dots.

Another gridfinity library, microfinity on PyPI, is a fork of cq-gridfinity. It is not pinned
here, since its CadQuery pin may not match the shared OCP kernel.
