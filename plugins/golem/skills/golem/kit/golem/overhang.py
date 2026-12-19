"""Support check: where a scene's print solids overhang air steeply enough to need supports.

    golem supports house.glb                  # 45 degrees, bridges up to 10 mm
    golem supports house.glb --angle 50 --bridge 6

A face needs support when it faces down more steeply than the angle (measured from vertical), is
above the bed, and has air under it rather than another solid of the model. Flat ceilings are
bridges when every patch of them is no wider than the bridge span; wider ones need support too. An
overhang strip narrower than the lip width (two lines) prints as a slight droop and is not flagged.

The bridge span of a patch is the diameter of the largest circle inside it, which is right for a
strip held along its long edges and too generous for a beam held only at its ends.

Writes <file>.overhangs.json beside the model (totals and the parts ranked by unsupported area) and
<stem>.overhang.glb, the faces that need support, for the viewer's overlay.
"""
from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

import numpy as np
import trimesh
from shapely.geometry import Polygon
from shapely.ops import polylabel, unary_union

from golem.printcheck import (ZUP_TO_YUP, _nearest_part, _print_solids, _scene_info, _slot_parts,
                              layer_from_config)

COLORS = {"overhang": [0.78, 0.16, 0.62, 1.0], "ceiling": [0.45, 0.2, 0.75, 1.0]}


def _patches(m, mask):
    """Connected patches of the masked faces, as lists of face indices."""
    idx = np.flatnonzero(mask)
    if not len(idx):
        return []
    adj = m.face_adjacency
    keep = mask[adj[:, 0]] & mask[adj[:, 1]]
    return [list(c) for c in trimesh.graph.connected_components(adj[keep], nodes=idx, min_len=1)]


def _span(m, faces):
    """Widest bridge across a flat patch: the diameter of the largest circle inside its outline."""
    shape = unary_union([Polygon(t[:, :2]) for t in m.triangles[faces] if Polygon(t[:, :2]).area > 1e-9])
    best = 0.0
    for g in getattr(shape, "geoms", [shape]):
        if not g.is_empty:
            best = max(best, 2 * g.exterior.distance(polylabel(g, tolerance=0.05)) if not g.interiors
                       else 2 * g.boundary.distance(polylabel(g, tolerance=0.05)))
    return best


def check(glb, angle=45.0, bridge=10.0, layer=None, lip=0.8):
    glb = Path(glb)
    stem = glb.name.split(".glb")[0]
    info = _scene_info(glb, stem)
    k = info.get("mm_per_unit")
    if not k:
        raise SystemExit(f"{stem}: the scene has no mm_per_unit; build it with a physical scale")
    layer = layer or layer_from_config()
    by_slot = _slot_parts(glb)
    solids = _print_solids(glb, stem, list(info["palette"]), by_slot, k)
    z0 = min(m.bounds[0][2] for m in solids.values())
    steep = -math.cos(math.radians(angle - 1.0))   # a degree of grace for faceted curves built at the limit

    overlay, parts, totals = trimesh.Scene(), {}, {"overhang": 0.0, "ceiling": 0.0, "bridge": 0.0}
    for slot, m in solids.items():
        # only the down-facing faces matter; judge them at a millimetre, since one big triangle can lie
        # half on a support and half over air
        facing = np.flatnonzero(m.face_normals[:, 2] < steep)
        if not len(facing):
            continue
        v, f = trimesh.remesh.subdivide_to_size(m.vertices, m.faces[facing], max_edge=1.0)
        m = trimesh.Trimesh(v, f, process=True)
        nz, c = m.face_normals[:, 2], m.triangles_center
        down = (nz < steep) & (c[:, 2] > z0 + layer)
        if down.any():   # resting on another solid is a contact, not an overhang
            idx = np.flatnonzero(down)
            probe = c[idx] - [0, 0, 0.05]
            held = np.zeros(len(idx), bool)
            for o in solids.values():
                held |= o.contains(probe)
            down[idx[held]] = False
        flat = down & (nz < -0.985)
        levels = {"overhang": down & ~flat, "ceiling": np.zeros(len(nz), bool)}
        for p in _patches(m, levels["overhang"]):   # a lip narrower than two lines prints without support
            if _span(m, p) < lip:
                levels["overhang"][p] = False
        for p in _patches(m, flat):   # a ceiling narrower than the bridge span prints as a bridge
            if _span(m, p) > bridge:
                levels["ceiling"][p] = True
            else:
                totals["bridge"] += float(m.area_faces[p].sum())
        for level, mask in levels.items():
            if not mask.any():
                continue
            area = m.area_faces[mask]
            totals[level] += float(area.sum())
            names = _nearest_part(by_slot.get(slot, []), c[mask] / k, 2.0 / k)
            for nm, a in zip(names, area):
                parts.setdefault(nm or f"({slot})", {"slot": slot, "overhang": 0.0, "ceiling": 0.0})[level] += float(a)
            sub = trimesh.Trimesh(m.vertices / k, m.faces[mask], process=False)
            sub.remove_unreferenced_vertices()
            sub.apply_transform(ZUP_TO_YUP)
            sub.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
                name=level, baseColorFactor=COLORS[level], metallicFactor=0.0, roughnessFactor=1.0))
            overlay.add_geometry(sub, node_name=f"support/{slot}/{level}", geom_name=f"{slot}-{level}")

    out = glb.with_name(f"{stem}.overhang.glb")
    if overlay.geometry:
        out.write_bytes(trimesh.exchange.gltf.export_glb(overlay))
    elif out.exists():
        out.unlink()
    top = sorted(parts.items(), key=lambda kv: -(kv[1]["overhang"] + kv[1]["ceiling"]))
    rec = {"angle": angle, "bridge_mm": bridge, "layer": layer, "file": out.name if overlay.geometry else None,
           "overhang_mm2": round(totals["overhang"], 1), "ceiling_mm2": round(totals["ceiling"], 1),
           "area_mm2": round(sum(float(m.area) for m in solids.values()), 1),
           "bridge_mm2": round(totals["bridge"], 1),
           "parts": [{"part": p, "slot": v["slot"], "overhang_mm2": round(v["overhang"], 1), "ceiling_mm2": round(v["ceiling"], 1)}
                     for p, v in top],
           "built": time.strftime("%Y-%m-%dT%H:%M:%S")}
    glb.with_name(f"{stem}.overhangs.json").write_text(json.dumps(rec, indent=1) + "\n")
    return rec


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("glb")
    ap.add_argument("--angle", type=float, default=45.0, help="steepest printable overhang, degrees from vertical")
    ap.add_argument("--bridge", type=float, default=10.0, help="widest ceiling that prints as a bridge, mm")
    ap.add_argument("--layer", type=float, help="layer height in mm (default: golem config)")
    a = ap.parse_args(argv)
    r = check(a.glb, a.angle, a.bridge, a.layer)
    print(f"supports at {r['angle']:g} degrees: {r['overhang_mm2']:.0f} mm2 overhang, {r['ceiling_mm2']:.0f} mm2 ceiling "
          f"wider than {r['bridge_mm']:g} mm ({r['bridge_mm2']:.0f} mm2 bridges)")
    for p in r["parts"][:12]:
        print(f"  {p['part']:32} {p['slot']:8} overhang {p['overhang_mm2']:7.1f}  ceiling {p['ceiling_mm2']:7.1f} mm2")


if __name__ == "__main__":
    main()
