"""A gridfinity bin with a finger notch cut in the front wall: cq-gridfinity makes the bin,
build123d makes the cut. Copy this into <models>/models/ and change it.

  ~/.golem/venv/bin/python models/notched_bin.py [--out exports] [--param notch_w=30 ...]

Writes <name>.stl, <name>.step and <name>.cad.json (the part manifest) to --out.
"""
from build123d import Circle, Plane, Pos, Rectangle, extrude
from cqgridfinity import GridfinityBox
from golem.part import emit, params, to_build123d

P = params(length_u=1, width_u=2, height_u=4, lite=False, wall=1.0, notch_w=20.0, notch_d=16.0)
NAME = "notched_bin_{length_u}x{width_u}x{height_u}".format(**P)


def build():
    box = GridfinityBox(P["length_u"], P["width_u"], P["height_u"], lite_style=P["lite"], wall_th=P["wall"])
    solid, _ = to_build123d(box.render())
    bb = solid.bounding_box()
    top, front = bb.max.Z, bb.min.Y
    r = P["notch_w"] / 2
    zc = top - P["notch_d"] + r
    # One 2D profile (a round-bottomed slot) extruded through the wall. Cutting a box and a
    # cylinder separately leaves their tangent faces coincident, which meshes non-manifold.
    wall = Plane(origin=(0, front, 0), x_dir=(1, 0, 0), z_dir=(0, -1, 0))  # local y is world Z
    profile = Pos(0, zc) * Circle(r) + Pos(0, (zc + top + 5) / 2) * Rectangle(2 * r, top + 5 - zc)
    notch = extrude(wall * profile, amount=10, both=True)
    return solid - notch


if __name__ == "__main__":
    emit(build(), NAME, P)
