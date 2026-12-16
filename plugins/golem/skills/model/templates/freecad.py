"""Build <name>.FCStd: a parametric FreeCAD model driven by a Params spreadsheet.

fp.save also writes STEP, STL and the golem viewer model.

Run with FreeCAD's interpreter:
    /Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd <this script>
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# FreeCAD's interpreter cannot see golem's venv, so put golem's helper folder on the path.
sys.path.insert(0, os.path.join(os.environ.get("GOLEM_HOME", os.path.expanduser("~/.golem")), "lib"))

from golem import fcparam as fp  # noqa: E402

OUT = os.path.join(HERE, "part.FCStd")

PARAMS = [
    ("length", "40", "outer length"),
    ("width", "20", "outer width"),
    ("height", "10", "overall height"),
    ("corner", "3", "vertical corner radius; keep below half the width"),
]


def main():
    doc = fp.new_doc("part")
    fp.make_params(doc, PARAMS)
    body = fp.new_body(doc, "Part")
    profile = fp.rounded_rect_sketch(body, "Profile", "0", "Params.length", "Params.width", "Params.corner")
    fp.pad(body, "Block", profile, "Params.height")
    fp.report(doc)
    fp.save(doc, OUT)


main()
