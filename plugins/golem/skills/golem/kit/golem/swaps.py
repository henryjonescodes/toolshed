"""Color swaps by layer: which filaments each layer needs, how many swaps that costs, and which parts cause them.

    python -m golem.swaps house.glb                     # extruders from golem's config
    python -m golem.swaps house.glb --extruders 1       # as if every filament shared one nozzle
    python -m golem.swaps house.glb --suggest           # which recolors save the most swaps

Slots that name the same spool in the print palette count as one filament, so two slots printed in
the same black never swap. On a printer with more than one extruder, each filament's "nozzle" in
the print palette (default 1) says where it is loaded; a swap is a filament change on one nozzle,
and moving between nozzles is counted apart as a nozzle switch, which needs no purge.

The count is a slicer's best case: within a layer each nozzle starts on the filament it ended the
last layer with when that filament is still needed, and ends on one the next layer needs. A part
"causes" a swap on a layer when it is the only piece of its filament on that layer and the nozzle
had other work there, so removing or recoloring it saves that swap.

Writes <file>.swaps.json beside the model: per-layer heights and filament sets, swap totals for one
nozzle and for the configured extruders, and the parts ranked by the swaps they cause.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from golem.printcheck import _config, _print_solids, _scene_info, _slot_parts, layer_from_config


def extruders_from_config():
    return int((_config("Extruders") or [1])[0])


def _present(meshes, zs):
    """Which layer heights cut through any of these meshes (a triangle spans the height)."""
    if not meshes:
        return np.zeros(len(zs), bool)
    tz = np.concatenate([m.triangles[:, :, 2] for m in meshes])
    lo, hi = np.sort(tz.min(1)), np.sort(tz.max(1))
    return (np.searchsorted(lo, zs, "right") - np.searchsorted(hi, zs, "left")) > 0


def _count(sets, nozzle_of):
    """Swaps and nozzle switches over a list of per-layer filament sets."""
    swaps = np.zeros(len(sets), int)
    switches = np.zeros(len(sets), int)
    cur = {}
    for i, s in enumerate(sets):
        nxt = sets[i + 1] if i + 1 < len(sets) else set()
        groups = {}
        for f in s:
            groups.setdefault(nozzle_of(f), set()).add(f)
        for nz, g in groups.items():
            swaps[i] += len(g) - (1 if cur.get(nz) in g else 0) if nz in cur else len(g) - 1
            keep = [f for f in g if f in nxt]
            cur[nz] = keep[0] if keep else next(iter(g))
        switches[i] = max(0, len(groups) - 1)
    return swaps, switches


def analyze(glb, layer=None, extruders=None):
    glb = Path(glb)
    stem = glb.name.split(".glb")[0]
    info = _scene_info(glb, stem)
    k = info.get("mm_per_unit")
    if not k:
        raise SystemExit(f"{stem}: the scene has no mm_per_unit; build it with a physical scale")
    layer = layer or layer_from_config()
    extruders = extruders or extruders_from_config()
    spools = (info.get("palettes") or {}).get("print") or {}
    fil = {s: (spools.get(s) or {}).get("name") or s for s in info["palette"]}
    noz = {}
    for s, f in fil.items():
        noz.setdefault(f, int((spools.get(s) or {}).get("nozzle", 1)) if extruders > 1 else 1)

    by_slot = _slot_parts(glb)
    solids = _print_solids(glb, stem, list(info["palette"]), by_slot, k)
    zmin = min(m.bounds[0][2] for m in solids.values())
    zmax = max(m.bounds[1][2] for m in solids.values())
    zs = np.arange(zmin + layer / 2, zmax, layer)              # mm, slice heights
    have = {s: _present([m], zs) for s, m in solids.items()}
    names = sorted(set(fil.values()))
    sets = [{fil[s] for s in have if have[s][i]} for i in range(len(zs))]

    one, _ = _count(sets, lambda f: 1)
    many, switches = _count(sets, lambda f: noz[f])

    # parts that alone carry their filament on a layer where that nozzle also prints something else
    cause = {}
    for slot, parts in by_slot.items():
        f = fil.get(slot, slot)
        per = {name: _present([m], zs / k) for name, m in parts}
        count = sum(per.values()) if per else np.zeros(len(zs), int)
        busy = np.array([sum(1 for g in s if noz[g] == noz[f]) > 1 for s in sets])
        for name, p in per.items():
            n = int((p & (count == 1) & busy).sum())
            if n:
                cause[name] = {"part": name, "slot": slot, "filament": f, "layers": n}
    top = sorted(cause.values(), key=lambda r: -r["layers"])

    rec = {
        "layer": layer, "extruders": extruders, "nozzles": noz, "filaments": names,
        "z0_mm": round(float(zmin), 3), "z_mm": [round(float(z), 3) for z in zs],
        "sets": [sorted(s) for s in sets],
        "swaps_one": one.tolist(), "swaps": many.tolist(), "switches": switches.tolist(),
        "total_one": int(one.sum()), "total": int(many.sum()), "total_switches": int(switches.sum()),
        "mm_per_unit": k, "parts": top[:40], "built": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    glb.with_name(f"{stem}.swaps.json").write_text(json.dumps(rec) + "\n")
    return rec


def suggest(glb, layer=None, extruders=None, top=15):
    """Recolor what-ifs: for each part family (instances .2, .3 ... together) and each other filament,
    the swaps and nozzle switches saved if the family printed in that filament. Counted on the raw
    parts, so totals can differ a little from analyze(); the differences are what matter."""
    glb = Path(glb)
    stem = glb.name.split(".glb")[0]
    info = _scene_info(glb, stem)
    k = info.get("mm_per_unit")
    layer = layer or layer_from_config()
    extruders = extruders or extruders_from_config()
    spools = (info.get("palettes") or {}).get("print") or {}
    fil = {s: (spools.get(s) or {}).get("name") or s for s in info["palette"]}
    noz = {}
    for s, f in fil.items():
        noz.setdefault(f, int((spools.get(s) or {}).get("nozzle", 1)) if extruders > 1 else 1)
    by_slot = _slot_parts(glb)
    zmin = min(m.bounds[0][2] for ps in by_slot.values() for _, m in ps)
    zmax = max(m.bounds[1][2] for ps in by_slot.values() for _, m in ps)
    zs = np.arange(zmin + layer / k / 2, zmax, layer / k)
    names = sorted(set(fil.values()))
    count = {f: np.zeros(len(zs), int) for f in names}
    family = {}
    for slot, parts in by_slot.items():
        for name, m in parts:
            p = _present([m], zs).astype(int)
            count[fil[slot]] += p
            fam = family.setdefault((name.rsplit(".", 1)[0] if name.rsplit(".", 1)[-1].isdigit() else name, slot), np.zeros(len(zs), int))
            fam += p

    def total(c):
        sets = [{f for f in names if c[f][i] > 0} for i in range(len(zs))]
        sw, switch = _count(sets, lambda f: noz[f])
        return int(sw.sum()), int(switch.sum())

    base = total(count)
    rows = []
    for (fam, slot), p in family.items():
        f = fil[slot]
        for g in names:
            if g == f:
                continue
            c = dict(count)
            c[f], c[g] = count[f] - p, count[g] + p
            sw, switch = total(c)
            if (base[0] - sw) + (base[1] - switch) > 0:
                rows.append({"part": fam, "slot": slot, "from": f, "to": g,
                             "swaps_saved": base[0] - sw, "switches_saved": base[1] - switch})
    rows.sort(key=lambda r: -(r["swaps_saved"] + r["switches_saved"]))
    return base, rows[:top] if top else rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("glb")
    ap.add_argument("--layer", type=float, help="layer height in mm (default: golem config)")
    ap.add_argument("--extruders", type=int, help="nozzles printing at once (default: golem config)")
    ap.add_argument("--suggest", type=int, nargs="?", const=15, metavar="N", help="rank the N recolors that save the most swaps")
    a = ap.parse_args(argv)
    if a.suggest is not None:
        base, rows = suggest(a.glb, a.layer, a.extruders, a.suggest)
        print(f"{base[0]} swaps + {base[1]} nozzle switches (counted on parts); recolor to save:")
        for r in rows:
            print(f"  {r['part']:28} {r['from']:16} -> {r['to']:16} saves {r['swaps_saved']:3} swaps, {r['switches_saved']:3} switches")
        return
    r = analyze(a.glb, a.layer, a.extruders)
    print(f"{len(r['z_mm'])} layers at {r['layer']} mm: {r['total_one']} swaps on one nozzle; "
          f"{r['total']} swaps + {r['total_switches']} nozzle switches on {r['extruders']} ({r['nozzles']})")
    for p in r["parts"][:8]:
        print(f"  {p['part']:32} {p['filament']:16} sole piece on {p['layers']} busy layers")


if __name__ == "__main__":
    main()
