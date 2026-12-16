"""<One line: what the part is and what it is for.>

Run with golem's python (~/.golem/venv/bin/python). Writes STEP and STL to the models
folder's exports/ and shows the part in the OCP viewer if one is running.
"""

from pathlib import Path

from build123d import Align, Box
from golem.cadkit import finish

# The models folder root: adjust the number of .parent hops to where this script sits.
CAD = Path(__file__).resolve().parent.parent

# Parameters (mm)
LENGTH = 40.0
WIDTH = 20.0
HEIGHT = 10.0

NAME = "part"


def build():
    # Sit the part on Z = 0 so the slicer needs no reorienting.
    return Box(LENGTH, WIDTH, HEIGHT, align=(Align.CENTER, Align.CENTER, Align.MIN))


if __name__ == "__main__":
    finish(build(), NAME, CAD / "exports")
