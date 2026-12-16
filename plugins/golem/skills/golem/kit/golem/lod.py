"""Level-of-detail variants of a scene GLB, registered beside it so the viewer can switch between them.

    python -m golem.lod house.glb --tol 0.02 0.05 --min-size 0.3
    python -m golem.lod house.glb --list
    python -m golem.lod house.glb --mix               # compose <stem>.lodmix.json into the "mix" variant

Each variant is <stem>.lod-<label>.glb beside the model, listed in <stem>.lods.json with its triangle
count and how it was made. A scene script registers hand-made variants the same way with
`--variant <label>` (for example a build at `--param detail=0`).

Optimizing works per part, so names, groups and filament slots survive:
  --tol T        merge near-coplanar faces of each watertight body within T model units (manifold simplify)
  --min-size S   drop bodies whose bounding-box diagonal is under S (pebbles, small props)
  --keep A,B     part-name prefixes the size cull never touches (default windows,trim,doors)
  --remove L     take variant L out of the registry and delete its file
Bodies that are not watertight are kept as they are; the report counts them.

A mix picks each part from a variant: <stem>.lodmix.json maps a part name, a group name or "*" to a
variant label ("" is the full model), the most specific entry winning. Variants keep part names, so
the mix is the full model with chosen parts swapped for their simpler selves, written as the "mix"
variant and checked like any other. The viewer's outliner edits that file.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import trimesh


def lods_path(glb) -> Path:
    glb = Path(glb)
    return glb.with_name(glb.name.split(".")[0] + ".lods.json")


def variant_path(glb, label) -> Path:
    glb = Path(glb)
    return glb.with_name(f"{glb.name.split('.')[0]}.lod-{label}.glb")


def record(glb, label, tris, **how):
    """Add or replace one variant in the registry beside the base model."""
    p = lods_path(glb)
    reg = json.loads(p.read_text()) if p.exists() else []
    reg = [r for r in reg if r["label"] != label]
    reg.append({"label": label, "file": variant_path(glb, label).name, "tris": int(tris),
                "built": time.strftime("%Y-%m-%dT%H:%M:%S"), **how})
    p.write_text(json.dumps(sorted(reg, key=lambda r: -r["tris"]), indent=1) + "\n")
    return p


def _bodies(mesh):
    """Connected pieces of a mesh, without trimesh.split (which needs networkx for its repair pass)."""
    mesh = mesh.copy()
    mesh.merge_vertices(merge_tex=True, merge_norm=True)
    comps = trimesh.graph.connected_components(mesh.face_adjacency, nodes=np.arange(len(mesh.faces)), engine="scipy")
    for c in comps:
        b = trimesh.Trimesh(mesh.vertices, mesh.faces[c], process=False)
        b.remove_unreferenced_vertices()
        yield b


def _simplify(mesh, tol, min_size):
    import manifold3d as mf
    kept, open_bodies = [], 0
    for body in _bodies(mesh):
        if min_size and np.linalg.norm(body.extents) < min_size:
            continue
        if tol and body.is_watertight and len(body.faces) > 12:
            m = mf.Manifold(mf.Mesh(vert_properties=np.asarray(body.vertices, np.float32),
                                    tri_verts=np.asarray(body.faces, np.uint32))).simplify(tol)
            r = m.to_mesh()
            if len(r.tri_verts):
                body = trimesh.Trimesh(np.asarray(r.vert_properties)[:, :3], np.asarray(r.tri_verts))
        elif not body.is_watertight:
            open_bodies += 1
        kept.append(body)
    return (trimesh.util.concatenate(kept) if kept else None), open_bodies


KEEP = ("windows", "trim", "doors")


def _publish(glb, sc, label, **how):
    """Write a variant scene, register it, and run the print and swap checks when it has a scale."""
    out = variant_path(glb, label)
    out.write_bytes(trimesh.exchange.gltf.export_glb(sc, include_normals=True))
    tris = sum(len(g.faces) for g in sc.geometry.values())
    record(glb, label, tris, **how)
    if sc.metadata.get("mm_per_unit"):
        from golem.printcheck import check, nozzles_from_config
        from golem.swaps import analyze
        for nz in nozzles_from_config():
            check(out, nz)
        analyze(out)
        from golem.overhang import check as supports
        supports(out)
    return out, tris


def mix_path(glb) -> Path:
    glb = Path(glb)
    return glb.with_name(glb.name.split(".")[0] + ".lodmix.json")


def mix(glb, choices=None, label="mix"):
    """Compose the full model with each part taken from the variant its choice names."""
    glb = Path(glb)
    choices = choices if choices is not None else json.loads(mix_path(glb).read_text())
    files = {r["label"]: glb.with_name(r["file"]) for r in (json.loads(lods_path(glb).read_text()) if lods_path(glb).exists() else [])}
    pick = lambda node: choices.get(node, choices.get(node.split("/")[0], choices.get("*", "")))
    sc = trimesh.load(glb, force="scene")
    nodes = list(sc.graph.nodes_geometry)
    wanted = {pick(n) for n in nodes} - {"", label}
    variants = {lab: trimesh.load(files[lab], force="scene") for lab in wanted if lab in files}
    swapped = dropped = 0
    for node in nodes:
        v = variants.get(pick(node))
        if v is None:
            continue
        geom = sc.graph[node][1]
        if node in v.graph.nodes_geometry:
            sc.geometry[geom] = v.geometry[v.graph[node][1]]
            swapped += 1
        else:
            sc.delete_geometry(geom)
            dropped += 1
    out, tris = _publish(glb, sc, label, mix=choices, swapped=swapped, dropped=dropped)
    return out, tris, swapped, dropped


def optimize(glb, label, tol=0.0, min_size=0.0, keep=KEEP):
    """Write one optimized variant of glb and register it; returns (path, tris before, tris after)."""
    sc = trimesh.load(glb, force="scene")
    before = sum(len(g.faces) for g in sc.geometry.values())
    dropped, open_total = [], 0
    for name, g in list(sc.geometry.items()):
        new, n_open = _simplify(g, tol, 0.0 if name.startswith(tuple(keep)) else min_size)
        open_total += n_open
        if new is None:
            dropped.append(name)
            sc.delete_geometry(name)
            continue
        try:
            new = new.smooth_shaded
        except Exception:
            pass
        new.visual = trimesh.visual.TextureVisuals(material=g.visual.material)
        sc.geometry[name] = new
    out, after = _publish(glb, sc, label, tol=tol, min_size=min_size, keep=list(keep), dropped=len(dropped), open_bodies=open_total)
    return out, before, after, dropped


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("glb")
    ap.add_argument("--tol", type=float, nargs="*", default=[], help="one variant per tolerance")
    ap.add_argument("--min-size", type=float, default=0.0)
    ap.add_argument("--label", help="label for a single variant (default from the settings)")
    ap.add_argument("--keep", default=",".join(KEEP))
    ap.add_argument("--remove")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--mix", action="store_true", help="compose <stem>.lodmix.json into the mix variant")
    a = ap.parse_args(argv)
    if a.mix:
        out, tris, swapped, dropped = mix(a.glb)
        print(f"mix: {swapped} parts from simpler variants, {dropped} dropped, {tris} tris -> {out.name}")
        return
    if a.remove:
        p = lods_path(a.glb)
        reg = json.loads(p.read_text()) if p.exists() else []
        for r in [r for r in reg if r["label"] == a.remove]:
            (p.parent / r["file"]).unlink(missing_ok=True)
        p.write_text(json.dumps([r for r in reg if r["label"] != a.remove], indent=1) + "\n")
        print(f"removed {a.remove}")
        return
    if a.list:
        p = lods_path(a.glb)
        for r in (json.loads(p.read_text()) if p.exists() else []):
            print(f"{r['label']:>12}  {r['tris']:>8} tris  {r['file']}")
        return
    for tol in a.tol or [0.0]:
        label = a.label if a.label and len(a.tol) <= 1 else f"t{tol:g}" + (f"-m{a.min_size:g}" if a.min_size else "")
        out, b, n, dropped = optimize(a.glb, label, tol, a.min_size, tuple(k for k in a.keep.split(",") if k))
        print(f"{label}: {b} -> {n} tris ({100 * n / max(b, 1):.0f}%), {len(dropped)} parts dropped -> {out.name}")


if __name__ == "__main__":
    main()
