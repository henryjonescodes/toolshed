"""Put a file some other tool made into the golem viewer.

    golem show <file.step|.stl|.3mf> [...] [--out <folder>]

STEP keeps its faces, so notes name them. STL and 3MF are plain meshes; a 3MF keeps its parts.
"""
import argparse
import json
import os
import sys
from pathlib import Path


def _mesh_scene(name, meshes):
    """meshes: [(part name, trimesh, colour)] in millimetres."""
    from golem.scene import Scene
    colors = list(dict.fromkeys(c for _, _, c in meshes))
    slots = {c: ("part" if len(colors) == 1 else f"color{i + 1}") for i, c in enumerate(colors)}
    sc = Scene(name, {slots[c]: c for c in colors}, unit="mm")
    for part, mesh, color in meshes:
        sc.add(part, mesh, slots[color])
    sc.mm_per_unit = 1.0
    return sc


def show(path, out=None):
    path = Path(path).resolve()
    # print/ holds only Studio projects, so a preview of one goes in the project's _out/
    folder = Path(out).resolve() if out else path.parent.parent / "_out" if path.parent.name == "print" else path.parent
    folder.mkdir(parents=True, exist_ok=True)
    stem = path.name.rsplit(".", 1)[0]
    kind = path.suffix.lower()
    if kind in (".step", ".stp"):
        import build123d as bd
        from golem.part import emit
        source = json.loads(os.environ.get("GOLEM_SOURCE") or "null")
        emit(bd.import_step(str(path)), stem, (source or {}).get("values"), out=str(folder),
             step=folder != path.parent, kind="freecad" if source else "cadquery",
             source=_source(source, folder))
        return folder / f"{stem}.glb"
    if kind == ".stl":
        import trimesh
        meshes = [(f"part/{stem}", trimesh.load(path), "#c9ced3")]
    elif kind == ".3mf":
        meshes = _from_3mf(path)
    else:
        sys.exit(f"golem show takes STEP, STL or 3MF, not {kind}")
    sc = _mesh_scene(stem, meshes)
    glb = folder / f"{stem}.glb"
    sc.export_glb(glb)
    sc.write_info(folder / f"{stem}.scene.json")
    from golem.review import viewer_url
    print(f"  review: {viewer_url(glb) or glb}")
    return glb


def _source(source, folder):
    """GOLEM_SOURCE as golem.fcparam sends it, in the shape golem.part.script_source writes."""
    if not source:
        return None
    return {"script": source["script"], "cwd": source["cwd"], "python": source["python"],
            "params": source.get("values", {}), "defaults": source.get("defaults", {}), "rebuild": source["rebuild"]}


def _from_3mf(path):
    """Each part where Studio puts it, in its filament's colour."""
    import trimesh
    from golem import studio3mf as s3
    proj = s3.read(str(path))
    out = []
    for obj in proj.objects:
        for part in obj.parts:
            if part.subtype != "normal_part":
                continue
            verts = s3.apply(s3.matmul(obj.transform, part.matrix), part.verts)
            slot = part.filament - 1
            color = proj.filaments[slot]["colour"][:7] if 0 <= slot < len(proj.filaments) else "#c9ced3"
            out.append((f"{obj.name}/{part.name}".replace(".stl", ""), trimesh.Trimesh(verts, part.tris), color))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="golem show", description=__doc__.split("\n")[0])
    ap.add_argument("files", nargs="+")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    for f in a.files:
        show(f, a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
