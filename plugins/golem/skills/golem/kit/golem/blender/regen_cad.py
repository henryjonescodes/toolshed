"""Rebuild CAD parts in a Blender file from their generators, after editing their cad_ params.

  Blender --background <file.blend> --python regen_cad.py -- [--all] [--object NAME] [--save <out.blend>]

Also runs from Blender's Text Editor with no arguments: it regenerates every object whose cad_
properties differ from its manifest, in the open file, and leaves saving to you.

An object qualifies when it came in with a part manifest (bambu_cad holding a "regen" command).
Its cad_<param> custom properties are compared with the manifest's params; when any differ
(or with --all) the generator runs into a temporary folder with the new params, and the new mesh
replaces the old one in place. The object's position, plate, materials, modifiers and other
custom properties stay as they are; only the mesh data changes. The manifest is updated, so a
later export carries the new params.
"""
import json
import os
import subprocess
import sys
import tempfile

import bpy

if "__file__" in globals():
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import studio3mf as s3  # noqa: E402


def expand(m, out, ps):
    argv = []
    for a in m["regen"]:
        if a == "{params}":
            for k, v in ps.items():
                argv += ["--param", f"{k}={v}"]
        else:
            argv.append(a.replace("{out}", out).replace("{python}", m.get("python") or "python3"))
    return argv


def edited_params(root, m):
    ps = dict(m.get("params") or {})
    for k in ps:
        if "cad_" + k in root:
            v = root["cad_" + k]
            ps[k] = v.to_list() if hasattr(v, "to_list") else v
    return ps


def body_of(root, name):
    meshes = [ob for ob in root.children_recursive if ob.type == "MESH"]
    named = [ob for ob in meshes if ob.get("bambu_part_name") == name]
    if len(named) == 1:
        return named[0]
    return meshes[0] if len(meshes) == 1 else None


def regen(root, force):
    m = json.loads(root["bambu_cad"])
    if not m.get("regen"):
        return "skip", "no regen command in its manifest"
    ps = edited_params(root, m)
    if ps == (m.get("params") or {}) and not force:
        return "skip", "params unchanged"
    body = body_of(root, m.get("name"))
    if body is None:
        return "fail", "cannot tell which child mesh is the generated body"
    with tempfile.TemporaryDirectory() as tmp:
        argv = expand(m, tmp, ps)
        run = subprocess.run(argv, cwd=m.get("cwd") or None, capture_output=True, text=True)
        if run.returncode != 0:
            return "fail", f"generator exit {run.returncode}: {(run.stderr or run.stdout).strip()[-400:]}"
        stl = os.path.join(tmp, (m.get("name") or "") + ".stl")
        if not os.path.exists(stl):
            stls = [f for f in os.listdir(tmp) if f.endswith(".stl")]
            if len(stls) != 1:
                return "fail", f"expected one STL in the output, found {stls}"
            stl = os.path.join(tmp, stls[0])
        verts, tris = s3.read_stl(stl)
        side = os.path.splitext(stl)[0] + ".cad.json"
        fresh = json.load(open(side)) if os.path.exists(side) else {}
    xs, ys, zs = [v[0] for v in verts], [v[1] for v in verts], [v[2] for v in verts]
    cx, cy, z0 = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, min(zs)
    old = body.data
    me = bpy.data.meshes.new(old.name)
    me.from_pydata([(x - cx, y - cy, z - z0) for x, y, z in verts], [], tris)
    me.update()
    for mat in old.materials:
        me.materials.append(mat)
    body.data = me
    if old.users == 0:
        bpy.data.meshes.remove(old)
    m["params"] = ps
    if fresh.get("stats"):
        m["stats"] = fresh["stats"]
    root["bambu_cad"] = json.dumps(m)
    size = [round(max(c) - min(c), 2) for c in (xs, ys, zs)]
    return "ok", f"{len(tris)} tris, size {size} mm, params {ps}"


def main(argv):
    force = "--all" in argv
    only = argv[argv.index("--object") + 1] if "--object" in argv else None
    results = []
    for root in bpy.data.objects:
        if "bambu_cad" not in root or (only and root.name != only):
            continue
        status, why = regen(root, force)
        results.append(status)
        print(f"  {status:4} {root.name}: {why}")
    print(f"regen_cad: {results.count('ok')} rebuilt, {results.count('skip')} unchanged, {results.count('fail')} failed")
    if "--save" in argv:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(argv[argv.index("--save") + 1]))
    if "fail" in results and bpy.app.background:
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
