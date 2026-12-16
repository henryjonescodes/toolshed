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
