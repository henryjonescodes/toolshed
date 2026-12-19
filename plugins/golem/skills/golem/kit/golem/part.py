"""The part manifest: every generated part leaves an STL (and STEP when it can) plus a
<name>.cad.json that says what made it and how to make it again.

In a model script (build123d or CadQuery):

    from golem.part import params, emit
    P = params(width=20.0, height=8.0, label="A")     # --param width=24 overrides, typed like the default
    shape = ...                                         # a build123d Shape/Part or a CadQuery Workplane
    emit(shape, "clip", P)                              # writes to --out, else build/ beside the script

For a file another tool made (a Blender script, a project tool that takes names, not params):

    golem record <file.stl> --kind cadquery --source tools/make_bins.py \
        --regen "{python} tools/make_bins.py {out} bin_1x2x7" [--param k=v ...] [--filament N]

Manifest keys: manifest (schema version), name, kind (build123d | cadquery | blender | mesh),
source (script path), params, regen (argv; {out} is the output folder, {params} expands to
--param k=v for every param, {python} is the interpreter that wrote the manifest), outputs,
filament (optional slot), stats (volume_mm3, size_mm, bad_edges), made (UTC time), cwd (where regen runs).
"""
import json
import os
import shlex
import sys
import time

SCHEMA = 1


def _typed(default, text):
    if isinstance(default, bool):
        return text.lower() in ("1", "true", "yes", "on")
    if isinstance(default, int):
        return int(float(text))
    if isinstance(default, float):
        return float(text)
    return text


def _argv_opts(argv):
    out, ps = None, {}
    i = 0
    while i < len(argv):
        if argv[i] == "--out" and i + 1 < len(argv):
            out = argv[i + 1]; i += 2; continue
        if argv[i] == "--param" and i + 1 < len(argv):
            k, _, v = argv[i + 1].partition("="); ps[k] = v; i += 2; continue
        i += 1
    return out, ps


_declared = {}


def declared():
    """(defaults, values) of the params() call this script made, for the viewer's Part panel."""
    return _declared.get("defaults", {}), _declared.get("values", {})


def params(**defaults):
    """Defaults overridden by --param k=v, or by the GOLEM_PARAMS JSON for scripts whose interpreter
    takes no arguments (FreeCAD). Unknown names are an error."""
    _, given = _argv_opts(sys.argv[1:])
    given = {**{k: str(v) for k, v in json.loads(os.environ.get("GOLEM_PARAMS") or "{}").items()}, **given}
    unknown = set(given) - set(defaults)
    if unknown:
        sys.exit(f"unknown --param {sorted(unknown)}; known: {sorted(defaults)}")
    values = {k: (_typed(v, given[k]) if k in given else v) for k, v in defaults.items()}
    _declared.update(defaults=defaults, values=values)
    return values


def out_dir(default=None):
    """--out, else build/ beside the script, so generated files never mix with written ones."""
    out, _ = _argv_opts(sys.argv[1:])
    path = os.path.abspath(out or default or os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "build"))
    os.makedirs(path, exist_ok=True)
    return path


def to_build123d(shape):
    import build123d as bd
    if isinstance(shape, bd.Shape):
        return shape, "build123d"
    if hasattr(shape, "val"):  # a CadQuery Workplane
        shape = shape.val()
    wrapped = getattr(shape, "wrapped", None)
    if wrapped is None:
        raise TypeError(f"not a build123d or CadQuery shape: {type(shape).__name__}")
    # CadQuery and build123d share the OCP kernel in the kit's venv, so the raw shape carries over
    return bd.Shape.cast(wrapped) if hasattr(bd.Shape, "cast") else bd.Solid(wrapped), "cadquery"


def stl_stats(path):
    """Volume, size, and edges not shared by exactly two triangles (0 for a watertight mesh)."""
    import collections
    import struct
    data = open(path, "rb").read()
    n = struct.unpack("<I", data[80:84])[0]
    vol, lo, hi = 0.0, [1e18] * 3, [-1e18] * 3
    index, edges = {}, collections.Counter()
    for i in range(n):
        f = struct.unpack("<12f", data[84 + 50 * i: 84 + 50 * i + 48])
        a, b, c = f[3:6], f[6:9], f[9:12]
        vol += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6
        ids = []
        for p in (a, b, c):
            for k in range(3):
                lo[k] = min(lo[k], p[k]); hi[k] = max(hi[k], p[k])
            ids.append(index.setdefault(tuple(round(x, 5) for x in p), len(index)))
        for u, v in ((ids[0], ids[1]), (ids[1], ids[2]), (ids[2], ids[0])):
            edges[(min(u, v), max(u, v))] += 1
    bad = sum(1 for k in edges.values() if k != 2)
    return {"volume_mm3": round(vol, 3), "size_mm": [round(hi[k] - lo[k], 3) for k in range(3)], "bad_edges": bad}


def write_manifest(stl, name, kind, source, ps, regen, filament=None, extra=None):
    m = {
        "manifest": SCHEMA, "name": name, "kind": kind,
        "source": os.path.abspath(source) if source else None,
        "params": ps, "regen": regen,
        "outputs": {"stl": os.path.abspath(stl)},
        "stats": stl_stats(stl),
        "made": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "cwd": os.getcwd(),
    }
    step = os.path.splitext(stl)[0] + ".step"
    if os.path.exists(step):
        m["outputs"]["step"] = os.path.abspath(step)
    if filament is not None:
        m["filament"] = int(filament)
    if extra:
        m.update(extra)
    path = os.path.splitext(stl)[0] + ".cad.json"
    with open(path, "w") as f:
        json.dump(m, f, indent=2)
    return path, m


def review_glb(part, stl, name, source=None, features=None, tolerance=0.01, angular=0.1):
    """<name>.glb and <name>.scene.json beside an STL: the part in the golem viewer, face by face."""
    from golem.brep import face_mesh
    from golem.scene import Scene

    mesh, faces = face_mesh(part, tolerance, angular, features)
    stem = os.path.splitext(stl)[0]
    sc = Scene(name, {"part": "#c9ced3"}, unit="mm")
    sc.add(f"part/{name}", mesh, "part")
    sc.mm_per_unit = 1.0
    sc.source = source
    stats = stl_stats(stl)
    sc.cad = {"part": f"part/{name}", "faces": faces, "volume_mm3": stats["volume_mm3"],
              "valid": bool(part.is_valid), "bad_edges": stats["bad_edges"],
              "files": [os.path.basename(f) for f in (stl, stem + ".step") if os.path.exists(f)]}
    sc.export_glb(stem + ".glb")
    sc.write_info(stem + ".scene.json")
    return stem + ".glb"


def emit(shape, name, ps=None, out=None, step=True, filament=None, tolerance=0.01, angular=0.1,
         features=None, source=None, kind=None):
    """Export STL, STEP, the viewer's GLB and the manifest, and print the numbers. Returns the manifest.

    features names regions of the part so a note can say which one was clicked:
    {"lip": lip_solid} or {"lip": (lip_solid, ["lip_h"])} with the params that shape it.
    A trimesh (a part another generator made, such as Gridfinity Extended) exports as a mesh."""
    if type(shape).__name__ == "Trimesh":
        return _emit_mesh(shape, name, ps, out, filament, source, kind)
    import build123d as bd
    part, shape_kind = to_build123d(shape)
    folder = os.path.abspath(out) if out else out_dir()
    os.makedirs(folder, exist_ok=True)
    stl = os.path.join(folder, name + ".stl")
    bd.export_stl(part, stl, tolerance=tolerance, angular_tolerance=angular)
    if step:
        bd.export_step(part, os.path.join(folder, name + ".step"))
    script = os.path.abspath(sys.argv[0])
    regen = ["{python}", script, "--out", "{out}", "{params}"]
    source = source or script_source(folder)
    glb = review_glb(part, stl, name, source, features, tolerance, angular)
    _, m = write_manifest(stl, name, kind or shape_kind, source["script"] if source else script,
                          ps or {}, source["rebuild"] if source else regen, filament,
                          {"python": sys.executable, "valid": bool(part.is_valid)})
    s = m["stats"]
    print(f"{name}: valid={m['valid']} volume={s['volume_mm3']} mm3 size={s['size_mm']} -> {stl}")
    from golem.review import viewer_url
    print(f"  review: {viewer_url(glb) or glb}")
    if s["bad_edges"]:
        print(f"WARNING {name}: {s['bad_edges']} non-manifold edges. Usually two cutters with coincident "
              "or tangent faces; build the cutter as one 2D profile and extrude it. Blender's bevel "
              "can crash on such a mesh, and slicers may repair it differently.")
    return m


def _emit_mesh(mesh, name, ps, out, filament, source, kind):
    from golem.review import viewer_url
    from golem.scene import Scene
    folder = os.path.abspath(out) if out else out_dir()
    os.makedirs(folder, exist_ok=True)
    stl = os.path.join(folder, name + ".stl")
    mesh.export(stl)
    script = os.path.abspath(sys.argv[0])
    source = source or script_source(folder)
    sc = Scene(name, {"part": "#c9ced3"}, unit="mm")
    sc.add(f"part/{name}", mesh, "part")
    sc.mm_per_unit = 1.0
    sc.source = source
    stem = os.path.join(folder, name)
    sc.export_glb(stem + ".glb")
    sc.write_info(stem + ".scene.json")
    _, m = write_manifest(stl, name, kind or "mesh", source["script"] if source else script, ps or {},
                          source["rebuild"] if source else ["{python}", script, "--out", "{out}", "{params}"],
                          filament, {"python": sys.executable, "valid": bool(mesh.is_watertight)})
    s = m["stats"]
    print(f"{name}: watertight={mesh.is_watertight} volume={s['volume_mm3']} mm3 size={s['size_mm']} -> {stl}")
    print(f"  review: {viewer_url(stem + '.glb') or stem + '.glb'}")
    if s["bad_edges"]:
        print(f"WARNING {name}: {s['bad_edges']} non-manifold edges")
    return m


def script_source(out):
    """What made this model and how to make it again, as the viewer and `golem rebuild` need it.
    None when not run from a script."""
    script = os.path.abspath(sys.argv[0]) if sys.argv and sys.argv[0].endswith(".py") else None
    if not script or os.path.dirname(script) == os.path.dirname(os.path.abspath(__file__)):
        return None
    defaults, values = declared()
    return {"script": script, "cwd": os.getcwd(), "params": values, "defaults": defaults,
            "rebuild": ["{python}", script, "--out", "{out}", "{params}"], "out": os.path.abspath(out),
            "python": sys.executable}


def expand_regen(m, out, ps=None):
    """The argv that rebuilds this part into folder out, with params ps (default: the manifest's)."""
    ps = m.get("params", {}) if ps is None else ps
    argv = []
    for a in m["regen"]:
        if a == "{params}":
            for k, v in ps.items():
                argv += ["--param", f"{k}={v}"]
        else:
            argv.append(a.replace("{out}", out).replace("{python}", m.get("python") or sys.executable))
    return argv


def _record(argv):
    stl = argv[0]
    opts = {"--kind": "mesh", "--source": None, "--regen": None, "--filament": None, "--name": None}
    ps = {}
    i = 1
    while i < len(argv):
        if argv[i] == "--param":
            k, _, v = argv[i + 1].partition("="); ps[k] = v
        elif argv[i] in opts:
            opts[argv[i]] = argv[i + 1]
        else:
            sys.exit(f"unknown option {argv[i]}")
        i += 2
    regen = shlex.split(opts["--regen"]) if opts["--regen"] else None
    name = opts["--name"] or os.path.splitext(os.path.basename(stl))[0]
    path, m = write_manifest(stl, name, opts["--kind"], opts["--source"], ps, regen, opts["--filament"],
                             {"python": sys.executable})
    print(f"{path}: {m['stats']}")


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] != "record":
        sys.exit(__doc__)
    _record(sys.argv[2:])
