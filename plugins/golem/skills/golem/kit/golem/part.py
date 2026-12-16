"""The part manifest: every generated part leaves an STL (and STEP when it can) plus a
<name>.cad.json that says what made it and how to make it again.

In a model script (build123d or CadQuery):

    from golem.part import params, emit
    P = params(width=20.0, height=8.0, label="A")     # --param width=24 overrides, typed like the default
    shape = ...                                         # a build123d Shape/Part or a CadQuery Workplane
    emit(shape, "clip", P)                              # writes to --out, else ./exports

For a file another tool made (a Blender script, a project tool that takes names, not params):

    python -m golem.part record <file.stl> --kind cadquery --source tools/make_bins.py \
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


def params(**defaults):
    """Defaults overridden by --param k=v on the command line. Unknown names are an error."""
    _, given = _argv_opts(sys.argv[1:])
    unknown = set(given) - set(defaults)
    if unknown:
        sys.exit(f"unknown --param {sorted(unknown)}; known: {sorted(defaults)}")
    return {k: (_typed(v, given[k]) if k in given else v) for k, v in defaults.items()}


def out_dir(default="exports"):
    out, _ = _argv_opts(sys.argv[1:])
    path = os.path.abspath(out or default)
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


def review_glb(stl, name):
    """<name>.glb beside an STL, so the part opens in the golem viewer for notes and print checks."""
    import trimesh
    from golem.scene import Scene

    sc = Scene(name, {"part": "#c9ced3"}, unit="mm")
    sc.add(f"part/{name}", trimesh.load(stl), "part")
    sc.mm_per_unit = 1.0
    path = os.path.splitext(stl)[0] + ".glb"
    sc.export_glb(path)
    sc.write_info(os.path.splitext(stl)[0] + ".scene.json")
    return path


def emit(shape, name, ps=None, out=None, step=True, filament=None, show=False, tolerance=0.01, angular=0.1):
    """Export STL, the viewer's GLB (and STEP), write the manifest, print the numbers. Returns the manifest."""
    import build123d as bd
    part, kind = to_build123d(shape)
    folder = os.path.abspath(out) if out else out_dir()
    os.makedirs(folder, exist_ok=True)
    stl = os.path.join(folder, name + ".stl")
    bd.export_stl(part, stl, tolerance=tolerance, angular_tolerance=angular)
    if step:
        bd.export_step(part, os.path.join(folder, name + ".step"))
    glb = review_glb(stl, name)
    script = os.path.abspath(sys.argv[0])
    regen = ["{python}", script, "--out", "{out}", "{params}"]
    _, m = write_manifest(stl, name, kind, script, ps or {}, regen, filament,
                          {"python": sys.executable, "valid": bool(part.is_valid)})
    s = m["stats"]
    print(f"{name}: valid={m['valid']} volume={s['volume_mm3']} mm3 size={s['size_mm']} -> {stl}")
    print(f"  review: {glb}")
    if s["bad_edges"]:
        print(f"WARNING {name}: {s['bad_edges']} non-manifold edges. Usually two cutters with coincident "
              "or tangent faces; build the cutter as one 2D profile and extrude it. Blender's bevel "
              "can crash on such a mesh, and slicers may repair it differently.")
    if show:
        try:
            from ocp_viewer import show as _show
            _show(part, names=[name])
        except Exception as exc:  # a missing viewer must not block exports
            print(f"viewer: skipped ({exc})")
    return m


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
