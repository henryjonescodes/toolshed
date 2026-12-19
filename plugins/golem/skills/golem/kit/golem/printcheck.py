"""Printability check: where a scene is too thin for a nozzle, measured on its per-slot print solids.

    golem check house.glb               # every nozzle in golem's config
    golem check house.glb --nozzle 0.4 0.2
    golem check house.glb --where              # where the flagged faces are, per part
    golem check house.glb --where main/roof    # just those parts

Reads <stem>_<slot>.stl beside the model (a scene script writes them with --print), or builds the
same per-slot solids from the GLB when they are missing (a detail version from golem.lod), and
the scale the scene recorded. Each face's local thickness is the distance along its inward normal to the
far side of the same solid. Side and sloped faces are judged by the horizontal width a layer
sees there (the thickness over the normal's horizontal part), against the nozzle: under one
width is red (the slicer drops or fuses it), under two amber (a single line, fragile). Faces
that point up or down measure a height, judged against the layer: under half a layer is red
(it rounds away), under two layers amber. A flat face under HAIRLINE thick is modelling noise
(two surfaces missing each other by microns), which no slicer can see, so it is not flagged. Writes <stem>.check-n<nozzle>.glb, an overlay in
model units, and lists it in <stem>.checks.json with the flagged area per part (each flagged face
goes to the nearest part of its own slot).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
from pathlib import Path

import numpy as np
import trimesh

ZUP_TO_YUP = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]], dtype=float)
COLORS = {"red": [0.86, 0.12, 0.1, 1.0], "amber": [0.98, 0.62, 0.05, 1.0]}


def _config(key):
    cfg = Path(os.environ.get("GOLEM_HOME", Path.home() / ".golem")) / "config.md"
    m = re.search(rf"^- {key}: `([^`]+)`", cfg.read_text(), re.M) if cfg.exists() else None
    return [float(v) for v in re.split(r"[ ,]+", m.group(1).strip())] if m else None


def nozzles_from_config():
    return _config("Nozzles") or [0.4]


def layer_from_config():
    return (_config("Layer") or [0.2])[0]


def thickness(mesh):
    """Per-face local thickness: the hit distance of a ray cast inward from each face centre."""
    n = mesh.face_normals
    origins = mesh.triangles_center - n * 1e-4
    t = np.full(len(mesh.faces), np.inf)
    locs, ray, _ = mesh.ray.intersects_location(origins, -n, multiple_hits=False)
    if len(ray):
        t[ray] = np.linalg.norm(locs - origins[ray], axis=1)
    return t


def _slot_parts(glb):
    """Each part of the GLB as a Z-up mesh in model units, grouped by its slot (material name)."""
    sc = trimesh.load(glb, force="scene")
    out = {}
    for node in sc.graph.nodes_geometry:
        T, g = sc.graph[node]
        geom = sc.geometry[g]
        m = geom.copy()
        m.apply_transform(np.linalg.inv(ZUP_TO_YUP) @ T)
        slot = getattr(getattr(geom.visual, "material", None), "name", None)
        out.setdefault(slot, []).append((node, m))
    return out


def _nearest_part(parts, pts, pad):
    """Name each point after the part of its slot whose surface is nearest."""
    best = np.full(len(pts), np.inf)
    names = np.array([""] * len(pts), dtype=object)
    for node, m in parts:
        lo, hi = m.bounds
        near = np.all((pts >= lo - pad) & (pts <= hi + pad), axis=1)
        if not near.any():
            continue
        _, d, _ = m.nearest.on_surface(pts[near])
        idx = np.flatnonzero(near)
        better = d < best[idx]
        best[idx[better]] = d[better]
        names[idx[better]] = node
    return names


def _scene_info(glb, stem):
    """The scene record for this file, or for the model it is a version of."""
    for name in (stem, stem.split(".")[0]):
        f = glb.with_name(f"{name}.scene.json")
        if f.exists():
            return json.loads(f.read_text())
    raise SystemExit(f"no scene.json beside {glb.name}")


def _print_solids(glb, stem, order, by_slot, k):
    """Per-slot print solids in mm: the scene's STLs when they exist, else built from the GLB."""
    stls = {s: glb.with_name(f"{stem}_{s}.stl") for s in order}
    if all(f.exists() for f in stls.values()):
        return {s: trimesh.load(f) for s, f in stls.items()}
    from golem.scene import slot_solids
    solids = slot_solids({s: [m for _, m in by_slot.get(s, [])] for s in order})
    for m in solids.values():
        m.apply_scale(k)
    return solids


HAIRLINE = 0.05   # mm


def flag(m, nozzle, layer):
    """Per-face thickness and the red and amber masks for one print solid in mm."""
    t = thickness(m)
    nz = np.abs(m.face_normals[:, 2])
    flat = nz > 0.7
    w = t / np.sqrt(np.clip(1 - nz ** 2, 0.25, 1))   # layer width across a sloped wall
    hair = flat & (t < HAIRLINE)
    red = ~hair & np.where(flat, t < layer / 2, w < nozzle)
    amber = ~hair & ~red & np.where(flat, t < 2 * layer - 0.01, w < 2 * nozzle - 0.01)
    return t, red, amber


def _flagged(glb, nozzle, layer):
    """Yield (slot, solid in mm, thickness, red, amber, part name per face, mm per unit, seam) for each slot.
    A thin face whose outside is another slot's solid is a seam (a color sliver the slicer merges into its
    neighbour, not a feature that fails), so it is moved out of red into seam."""
    glb = Path(glb)
    stem = glb.name.split(".glb")[0]
    info = _scene_info(glb, stem)
    k = info.get("mm_per_unit")
    if not k:
        raise SystemExit(f"{stem}: the scene has no mm_per_unit; build it with a physical scale")
    by_slot = _slot_parts(glb)
    solids = _print_solids(glb, stem, list(info["palette"]), by_slot, k)
    for slot, m in solids.items():
        t, red, amber = flag(m, nozzle, layer)
        seam = np.zeros(len(m.faces), bool)
        if red.any():
            idx = np.flatnonzero(red)
            probe = m.triangles_center[idx] + m.face_normals[idx] * 0.05
            for other, o in solids.items():
                if other != slot:
                    seam[idx] |= o.contains(probe)
        red &= ~seam
        names = np.array([""] * len(m.faces), dtype=object)
        bad = red | amber | seam
        if bad.any():
            names[bad] = _nearest_part(by_slot.get(slot, []), m.triangles_center[bad] / k, 2.0 / k)
        yield slot, m, t, red, amber, names, k, seam


def explain(glb, nozzle, layer=None, parts=None, top=8):
    """Where each flagged part's faces are: count, area, thickness, which way they face, and their
    extent in model units. The quick answer to "what on this part is too thin"."""
    layer = layer or layer_from_config()
    rows = []
    for slot, m, t, red, amber, names, k, seam in _flagged(glb, nozzle, layer):
        for name in sorted(set(names[red | amber]) - {""}):
            if parts and not any(name.startswith(p) for p in parts):
                continue
            sel = (red | amber) & (names == name)
            c = m.triangles_center[sel] / k
            nzs = m.face_normals[sel, 2]
            rows.append({
                "part": name, "slot": slot, "faces": int(sel.sum()),
                "red_mm2": float(m.area_faces[sel & red].sum()), "amber_mm2": float(m.area_faces[sel & amber].sum()),
                "t_mm": np.percentile(t[sel], [10, 50, 90]).round(2).tolist(),
                "facing": {"down": int((nzs < -0.7).sum()), "side": int((abs(nzs) <= 0.7).sum()), "up": int((nzs > 0.7).sum())},
                "lo": c.min(0).round(2).tolist(), "hi": c.max(0).round(2).tolist(),
            })
    rows.sort(key=lambda r: -(r["red_mm2"] * 10 + r["amber_mm2"]))
    return rows[:top] if top else rows


def check(glb, nozzle, layer=None):
    layer = layer or layer_from_config()
    glb = Path(glb)
    stem = glb.name.split(".glb")[0]
    overlay, parts, totals = trimesh.Scene(), {}, {"red": 0.0, "amber": 0.0, "seam": 0.0, "area": 0.0}
    for slot, m, t, red, amber, all_names, k, seam in _flagged(glb, nozzle, layer):
        totals["area"] += float(m.area)
        totals["seam"] += float(m.area_faces[seam].sum())
        for level, mask in (("red", red), ("amber", amber)):
            if not mask.any():
                continue
            sub = trimesh.Trimesh(m.vertices / k, m.faces[mask], process=False)
            sub.remove_unreferenced_vertices()
            area = m.area_faces[mask]
            totals[level] += float(area.sum())
            for nm, a in zip(all_names[mask], area):
                key = nm or f"({slot})"
                parts.setdefault(key, {"slot": slot, "red": 0.0, "amber": 0.0})[level] += float(a)
            sub.apply_transform(ZUP_TO_YUP)
            sub.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
                name=level, baseColorFactor=COLORS[level], metallicFactor=0.0, roughnessFactor=1.0))
            overlay.add_geometry(sub, node_name=f"check/{slot}/{level}", geom_name=f"{slot}-{level}")
    out = glb.with_name(f"{stem}.check-n{nozzle:g}.glb")
    if overlay.geometry:
        out.write_bytes(trimesh.exchange.gltf.export_glb(overlay))
    elif out.exists():
        out.unlink()
    reg_path = glb.with_name(f"{stem}.checks.json")
    reg = json.loads(reg_path.read_text()) if reg_path.exists() else []
    reg = [r for r in reg if r["nozzle"] != nozzle]
    top = sorted(parts.items(), key=lambda kv: -(kv[1]["red"] * 10 + kv[1]["amber"]))
    reg.append({"nozzle": nozzle, "layer": layer, "file": out.name if overlay.geometry else None,
                "red_mm2": round(totals["red"], 1), "amber_mm2": round(totals["amber"], 1), "seam_mm2": round(totals["seam"], 1),
                "area_mm2": round(totals["area"], 1),
                "parts": [{"part": p, "slot": v["slot"], "red_mm2": round(v["red"], 1), "amber_mm2": round(v["amber"], 1)} for p, v in top],
                "built": time.strftime("%Y-%m-%dT%H:%M:%S")})
    reg_path.write_text(json.dumps(sorted(reg, key=lambda r: r["nozzle"]), indent=1) + "\n")
    return totals, top


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("glb")
    ap.add_argument("--nozzle", type=float, nargs="*", help="nozzle diameters in mm (default: golem config)")
    ap.add_argument("--layer", type=float, help="layer height in mm (default: golem config, else 0.2)")
    ap.add_argument("--where", nargs="*", metavar="PART", help="explain where flagged faces are, optionally for parts starting with these names")
    a = ap.parse_args(argv)
    if a.where is not None:
        for nz in a.nozzle or nozzles_from_config():
            print(f"nozzle {nz:g} mm (thickness in mm; extent in model units)")
            for r in explain(a.glb, nz, a.layer, a.where or None, top=0 if a.where else 12):
                f = r["facing"]
                print(f"  {r['part']:28} {r['slot']:6} red {r['red_mm2']:6.1f} amber {r['amber_mm2']:7.1f} mm2  t {r['t_mm']}"
                      f"  faces down/side/up {f['down']}/{f['side']}/{f['up']}  from {r['lo']} to {r['hi']}")
        return
    for nz in a.nozzle or nozzles_from_config():
        totals, top = check(a.glb, nz, a.layer)
        print(f"nozzle {nz:g} mm: {totals['red']:.0f} mm2 too thin, {totals['amber']:.0f} mm2 single-line, {totals['seam']:.0f} mm2 color seams")
        for p, v in top[:8]:
            print(f"  {p:32} red {v['red']:7.1f}  amber {v['amber']:7.1f} mm2")


if __name__ == "__main__":
    main()
