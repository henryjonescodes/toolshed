"""<One line: what the part is and what it is for.>

Run with golem's python (~/.golem/venv/bin/python). Writes STEP, STL, the viewer GLB and the part
manifest to --out, else build/ beside the script.
"""

from build123d import Align, Box
from golem.part import emit, params

# Parameters (mm); --param length=50 overrides one
P = params(length=40.0, width=20.0, height=10.0)

NAME = "part"


def build():
    """The part and its named regions, which the viewer lists and a pinned note reports."""
    # Sit the part on Z = 0 so the slicer needs no reorienting.
    low = (Align.CENTER, Align.CENTER, Align.MIN)
    body = Box(P["length"], P["width"], P["height"], align=low)
    return body, {"body": (body, ["length", "width", "height"])}


if __name__ == "__main__":
    part, features = build()
    emit(part, NAME, P, features=features)
