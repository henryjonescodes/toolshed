"""CAD faces for the viewer: tessellate a B-rep face by face, tag every vertex with its face, and
describe each face ("hole diameter 3.4", "top face at z 10") so a note can say what was clicked."""
from __future__ import annotations

import math

import numpy as np
import trimesh
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Sphere, GeomAbs_Torus

SIDES = {(0, 0, 1): "top", (0, 0, -1): "bottom", (0, -1, 0): "front", (0, 1, 0): "back",
         (1, 0, 0): "right", (-1, 0, 0): "left"}
AXES = {(0, 0, 1): "Z", (0, 1, 0): "Y", (1, 0, 0): "X"}


def _num(v):
    v = round(float(v), 2)
    return 0.0 if v == 0 else v


def _xyz(v):
    return [_num(v.X), _num(v.Y), _num(v.Z)]


def describe(face):
    """{kind, label, ...sizes} for a build123d face, in the script's Z-up millimetres."""
    s = BRepAdaptor_Surface(face.wrapped)
    kind = s.GetType()
    bb = face.bounding_box()
    mid = [_num((bb.min.X + bb.max.X) / 2), _num((bb.min.Y + bb.max.Y) / 2), _num((bb.min.Z + bb.max.Z) / 2)]
    info = {"kind": "surface", "center": mid, "size": _xyz(bb.size), "area": _num(face.area)}
    if kind == GeomAbs_Plane:
        n = face.normal_at(face.center())
        side = SIDES.get(tuple(int(round(c)) for c in (n.X, n.Y, n.Z))) if max(abs(n.X), abs(n.Y), abs(n.Z)) > 0.999 else None
        info.update(kind="plane", normal=_xyz(n))
        if side:
            axis = max(range(3), key=lambda i: abs((n.X, n.Y, n.Z)[i]))
            info["label"] = f"{side} face at {'xyz'[axis]} {mid[axis]:g}"
        else:
            info["label"] = "sloped face"
    elif kind == GeomAbs_Cylinder:
        cyl = s.Cylinder()
        r = cyl.Radius()
        o, d = cyl.Axis().Location(), cyl.Axis().Direction()
        axis = AXES.get(tuple(int(round(abs(c))) for c in (d.X(), d.Y(), d.Z())), "tilted")
        p = face.position_at(0.5, 0.5)
        n = face.normal_at(p)
        along = (p.X - o.X()) * d.X() + (p.Y - o.Y()) * d.Y() + (p.Z - o.Z()) * d.Z()
        out = (p.X - o.X() - along * d.X(), p.Y - o.Y() - along * d.Y(), p.Z - o.Z() - along * d.Z())
        inward = n.X * out[0] + n.Y * out[1] + n.Z * out[2] < 0
        full = s.LastUParameter() - s.FirstUParameter() > 2 * math.pi - 0.01
        info.update(kind="cylinder", diameter=_num(2 * r), radius=_num(r), axis=axis, inward=bool(inward))
        if full:
            info["label"] = f"{'hole' if inward else 'round boss'} ⌀{2 * r:.3g} along {axis}"
        else:
            info["label"] = f"{'inside' if inward else 'outside'} round r{r:.3g} along {axis}"
    elif kind == GeomAbs_Cone:
        info.update(kind="cone", label=f"chamfer or taper, {abs(math.degrees(s.Cone().SemiAngle())):.3g} deg")
    elif kind == GeomAbs_Torus:
        info.update(kind="torus", radius=_num(s.Torus().MinorRadius()), label=f"fillet r{s.Torus().MinorRadius():.3g}")
    elif kind == GeomAbs_Sphere:
        info.update(kind="sphere", radius=_num(s.Sphere().Radius()), label=f"sphere r{s.Sphere().Radius():.3g}")
    else:
        info["label"] = "curved surface"
    return info


def _feature_of(points, features):
    """The first declared feature whose surface the face's sample points lie on."""
    for name, shell, params in features:
        if all(shell.distance_to(p) < 0.06 for p in points):
            return name, params
    return None, []


def _features(spec):
    """{name: shape} or {name: (shape, [param names])} -> [(name, faces as one shape, params)]."""
    import build123d as bd
    from golem.part import to_build123d
    out = []
    for name, value in (spec or {}).items():
        shape, params = value if isinstance(value, tuple) else (value, [])
        solid, _ = to_build123d(shape)
        out.append((name, bd.Compound(children=list(solid.faces())), list(params)))
    return out


def face_mesh(part, tolerance=0.01, angular=0.1, features=None):
    """(trimesh with a _face vertex attribute, [face info]). Vertices are not shared between faces,
    so shading is smooth within a face and sharp across an edge."""
    import build123d as bd
    declared = _features(features)
    part.mesh(tolerance, angular)
    verts, tris, ids, faces = [], [], [], []
    base = 0
    for face in part.faces():
        v, t = face.tessellate(tolerance, angular)
        if not t:
            continue
        pts = np.array([(p.X, p.Y, p.Z) for p in v], dtype=np.float64)
        info = describe(face)
        info["id"] = len(faces)
        if declared:
            picks = t[:: max(1, len(t) // 5)][:5]
            samples = [bd.Vector(*pts[list(tri)].mean(axis=0)) for tri in picks]
            name, params = _feature_of(samples, declared)
            if name:
                info["feature"] = name
                if params:
                    info["params"] = params
        verts.append(pts)
        tris.append(np.array(t, dtype=np.int64) + base)
        ids.append(np.full(len(pts), info["id"], dtype=np.float32))
        faces.append(info)
        base += len(pts)
    mesh = trimesh.Trimesh(np.concatenate(verts), np.concatenate(tris), process=False)
    mesh.vertex_attributes["_face"] = np.concatenate(ids)
    return mesh, faces
