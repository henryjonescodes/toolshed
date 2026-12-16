"""Building blocks for parametric FreeCAD models driven by a Params spreadsheet.

Run model scripts that import this with FreeCAD's interpreter (freecadcmd). Every helper that
takes a dimension takes an expression string, so the feature stays bound to the spreadsheet,
for example "Params.outer_w - 2 * Params.wall". Plain numbers are expressions too ("0.8").
"""

import json
import math
import os
import subprocess
import sys

import FreeCAD as App
import Part
import Sketcher

V = App.Vector
_declared = {}


def new_doc(name):
    return App.newDocument(name)


def make_params(doc, params, name="Params"):
    """params: list of (alias, value or "=formula", note). Returns the sheet."""
    given = json.loads(os.environ.get("GOLEM_PARAMS") or "{}")
    defaults = {alias: value for alias, value, _ in params}
    params = [(alias, given.get(alias, value), note) for alias, value, note in params]
    _declared.update(defaults=defaults, values={alias: value for alias, value, _ in params})
    sheet = doc.addObject("Spreadsheet::Sheet", name)
    sheet.set("A1", "name")
    sheet.set("B1", "value")
    sheet.set("C1", "note")
    for row, (alias, value, note) in enumerate(params, start=2):
        sheet.set(f"A{row}", alias)
        sheet.set(f"B{row}", str(value))
        sheet.set(f"C{row}", note)
        sheet.setAlias(f"B{row}", alias)
    doc.recompute()
    return sheet


def new_body(doc, name):
    return doc.addObject("PartDesign::Body", name)


def _eval(obj, expr):
    return float(obj.evalExpression(expr))


def rounded_rect_sketch(body, name, z, w, d, r):
    """A fully constrained rounded rectangle centred on the origin at height z.

    z, w, d and r are expression strings. The sketch's constraints are named width, depth and
    radius, so they can also be edited by name in the GUI. r must stay above zero and below
    half the shorter side, or the sketch fails to solve.
    """
    sk = body.newObject("Sketcher::SketchObject", name)
    sk.MapMode = "Deactivated"
    gw, gd, gr, gz = (_eval(sk, e) for e in (w, d, r, z))
    a, b = gw / 2, gd / 2
    sk.Placement = App.Placement(V(0, 0, gz), App.Rotation())

    def arc(cx, cy, start):
        return Part.ArcOfCircle(Part.Circle(V(cx, cy, 0), V(0, 0, 1), gr), start, start + math.pi / 2)

    sk.addGeometry(
        [
            Part.LineSegment(V(-a + gr, -b, 0), V(a - gr, -b, 0)),
            Part.LineSegment(V(a, -b + gr, 0), V(a, b - gr, 0)),
            Part.LineSegment(V(a - gr, b, 0), V(-a + gr, b, 0)),
            Part.LineSegment(V(-a, b - gr, 0), V(-a, -b + gr, 0)),
            arc(a - gr, -b + gr, -math.pi / 2),
            arc(a - gr, b - gr, 0),
            arc(-a + gr, b - gr, math.pi / 2),
            arc(-a + gr, -b + gr, math.pi),
        ],
        False,
    )
    C = Sketcher.Constraint
    sk.addConstraint(
        [
            C("Tangent", 0, 2, 4, 1), C("Tangent", 4, 2, 1, 1),
            C("Tangent", 1, 2, 5, 1), C("Tangent", 5, 2, 2, 1),
            C("Tangent", 2, 2, 6, 1), C("Tangent", 6, 2, 3, 1),
            C("Tangent", 3, 2, 7, 1), C("Tangent", 7, 2, 0, 1),
            C("Horizontal", 0), C("Horizontal", 2), C("Vertical", 1), C("Vertical", 3),
            C("Equal", 4, 5), C("Equal", 5, 6), C("Equal", 6, 7),
            C("Symmetric", 4, 3, 6, 3, -1, 1),
        ]
    )
    for cname, con, expr in (
        ("width", C("DistanceX", 3, 1, 1, 1, gw), w),
        ("depth", C("DistanceY", 0, 1, 2, 1, gd), d),
        ("radius", C("Radius", 4, gr), r),
    ):
        sk.renameConstraint(sk.addConstraint(con), cname)
        sk.setExpression(f"Constraints.{cname}", expr)
    sk.setExpression("Placement.Base.z", z)
    sk.Visibility = False
    return sk


def loft(body, name, profile, sections, ruled=True, subtractive=False):
    kind = "PartDesign::SubtractiveLoft" if subtractive else "PartDesign::AdditiveLoft"
    feat = body.newObject(kind, name)
    feat.Profile = profile
    feat.Sections = list(sections)
    feat.Ruled = ruled
    return feat


def stepped_loft(body, prefix, sketches):
    """Loft each consecutive pair of sketches, so straight steps stay straight."""
    return [loft(body, f"{prefix}{i}", sketches[i], [sketches[i + 1]]) for i in range(len(sketches) - 1)]


def pad(body, name, sketch, length):
    feat = body.newObject("PartDesign::Pad", name)
    feat.Profile = sketch
    feat.setExpression("Length", length)
    return feat


def pocket(body, name, sketch, depth):
    """Cuts against the sketch normal: a sketch on a top face cuts downwards."""
    feat = body.newObject("PartDesign::Pocket", name)
    feat.Profile = sketch
    feat.setExpression("Length", depth)
    return feat


def edges_at_z(feature, z, max_abs_xy=None, tol=1e-6):
    """Edge names of a feature's shape whose vertices all sit at height z.

    max_abs_xy keeps only edges inside that half-width, for example to pick a cavity floor and
    not the outer base edges at the same height.
    """
    feature.Document.recompute()
    names = []
    for i, e in enumerate(feature.Shape.Edges, start=1):
        if not all(abs(v.Point.z - z) < tol for v in e.Vertexes):
            continue
        bb = e.BoundBox
        if max_abs_xy is not None and max(abs(bb.XMin), abs(bb.XMax), abs(bb.YMin), abs(bb.YMax)) > max_abs_xy:
            continue
        names.append(f"Edge{i}")
    return names


def fillet(body, name, feature, edges, radius):
    """Fillet named edges of a feature. The edge names are picked once, at build time.

    They survived resizing in testing because the topology stayed the same, but a change that
    adds or removes faces upstream can move the fillet to other edges.
    """
    feat = body.newObject("PartDesign::Fillet", name)
    feat.Base = (feature, edges)
    feat.setExpression("Radius", radius)
    return feat


def report(doc, label=""):
    """Recompute, then print errors and each body's validity, volume and bounding box."""
    doc.recompute()
    tag = f"[{label}] " if label else ""
    bad = [f"{o.Name}:{','.join(o.State)}" for o in doc.Objects if "Invalid" in o.State or "Error" in o.State]
    print(f"{tag}errors={bad}")
    for body in [o for o in doc.Objects if o.TypeId == "PartDesign::Body"]:
        s = body.Shape
        bb = s.BoundBox
        print(
            f"{tag}{body.Name} valid={s.isValid()} solids={len(s.Solids)} volume_mm3={s.Volume:.3f} "
            f"bbox_min=({bb.XMin:.3f}, {bb.YMin:.3f}, {bb.ZMin:.3f}) "
            f"bbox_max=({bb.XMax:.3f}, {bb.YMax:.3f}, {bb.ZMax:.3f})"
        )
    return bad


def set_param(doc, alias, value, sheet_name="Params"):
    sheet = doc.getObject(sheet_name)
    sheet.set(sheet.getCellFromAlias(alias), str(value))


def save(doc, path, review=True):
    """Save the FCStd, then put its bodies in the golem viewer through the same export as build123d
    parts. FreeCAD cannot import golem's venv, so the STEP goes through golem's Python."""
    doc.saveAs(path)
    print(f"wrote {path}")
    if not review:
        return
    stem = os.path.splitext(path)[0]
    shapes = [o.Shape for o in doc.Objects if o.TypeId == "PartDesign::Body" and not o.Shape.isNull()]
    if not shapes:
        return
    step = stem + ".step"
    (shapes[0] if len(shapes) == 1 else Part.makeCompound(shapes)).exportStep(step)
    home = os.environ.get("GOLEM_HOME") or os.path.expanduser("~/.golem")
    script = next((os.path.abspath(a) for a in sys.argv if a.endswith(".py")), None)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "GOLEM_PARAMS"))}
    env["PYTHONPATH"] = os.path.join(home, "lib")
    if script:
        freecadcmd = os.path.join(App.getHomePath(), "bin", "freecadcmd")
        env["GOLEM_SOURCE"] = json.dumps({"script": script, "cwd": os.getcwd(), "python": freecadcmd,
                                          "rebuild": [freecadcmd, script], **_declared})
    done = subprocess.run([os.path.join(home, "venv", "bin", "python"), "-m", "golem", "show", step],
                          env=env, capture_output=True, text=True)
    print(done.stdout + done.stderr, end="")
