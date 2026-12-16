"""Hang a scene as an ornament: find its center of mass and put a post and eyelet straight above it.

    from golem.ornament import add_hanger
    com = add_hanger(sc, mm_per_unit=1000 / SCALE)        # before sc.finish()

    python -m golem.ornament house.glb                     # report the center of mass of a built model

A hung ornament settles with its center of mass directly under the hanging point, so the eyelet
goes on the vertical line through it; anywhere else and the piece tilts. The mass comes from the
per-slot print solids (overlaps counted once), with an optional density per slot for a heavy
filament. The post starts inside the topmost surface on that line and rises clear of everything
around it, so the eyelet sits above the roofline.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import trimesh


def center_of_mass(by_slot, density=None):
    """{slot: [meshes]} in priority order -> (center xyz, total volume) in model units."""
    from golem.scene import slot_solids
    total, moment = 0.0, np.zeros(3)
    for slot, m in slot_solids(by_slot).items():
        if m.volume <= 0:
            continue
        w = m.volume * (density or {}).get(slot, 1.0)
        total += w
        moment += w * m.center_mass
    return moment / total, total


def _top_at(meshes, x, y, above):
    """Highest surface z on the vertical line at (x, y), or None."""
    best = None
    origin = np.array([[x, y, above]])
    for m in meshes:
        lo, hi = m.bounds
        if not (lo[0] <= x <= hi[0] and lo[1] <= y <= hi[1]):
            continue
        locs, _, _ = m.ray.intersects_location(origin, np.array([[0.0, 0.0, -1.0]]))
        if len(locs):
            z = float(locs[:, 2].max())
            best = z if best is None else max(best, z)
    return best


def hanger(center, top_z, clear_z, mm_per_unit, post_mm=2.4, ring_mm=9.0, wire_mm=2.2, sink_mm=2.0, facing=0.0):
    """A post from below top_z up past clear_z, capped by a ring standing in a vertical plane.

    Sizes are in mm on the physical output; facing turns the ring's plane (radians from x)."""
    u = 1.0 / mm_per_unit
    x, y = center[0], center[1]
    z0 = top_z - sink_mm * u
    ring_r, wire_r = (ring_mm - wire_mm) / 2 * u, wire_mm / 2 * u
    z_ring = max(clear_z, top_z) + 2.0 * u + ring_r + wire_r
    post = trimesh.creation.cylinder(radius=post_mm / 2 * u, segment=[[x, y, z0], [x, y, z_ring - ring_r]], sections=24)
    # a flat loop that prints standing without support: the hole peaks at 45 degrees and the outside
    # tapers into the post at 45 degrees, so no edge overhangs more steeply than that
    from shapely.geometry import Point
    r_out, r_in = ring_r + wire_r, ring_r - wire_r
    outer = Point(0, 0).buffer(r_out, 48).union(Point(0, -r_out * math.sqrt(2)).buffer(1e-6)).convex_hull
    inner = Point(0, 0).buffer(r_in, 48).union(Point(0, r_in * math.sqrt(2)).buffer(1e-6)).convex_hull
    ring = trimesh.creation.extrude_polygon(outer.difference(inner), 2 * wire_r)
    ring.apply_translation([0, 0, -wire_r])
    ring.apply_transform(trimesh.transformations.rotation_matrix(math.pi / 2, [1, 0, 0]))
    ring.apply_transform(trimesh.transformations.rotation_matrix(facing, [0, 0, 1]))
    ring.apply_translation([x, y, z_ring])
    return [post, ring]


def add_hanger(sc, mm_per_unit, slot=None, density=None, name="ornament/hanger", radius_mm=6.0, **kw):
    """Add a hanger over the scene's center of mass and return the center. slot defaults to the
    last palette slot (usually the base color). The post clears everything within radius_mm."""
    by_slot = {s: [p.mesh for p in sc.parts if p.slot == s] for s in sc.palette}
    com, _ = center_of_mass(by_slot, density)
    meshes = [p.mesh for p in sc.parts]
    zmax = max(m.bounds[1][2] for m in meshes)
    top = _top_at(meshes, com[0], com[1], zmax + 1.0)
    if top is None:
        raise SystemExit(f"nothing under the center of mass at ({com[0]:.2f}, {com[1]:.2f}) to fix a hanger to")
    r = radius_mm / mm_per_unit
    near = [m for m in meshes
            if m.bounds[0][0] - r <= com[0] <= m.bounds[1][0] + r and m.bounds[0][1] - r <= com[1] <= m.bounds[1][1] + r]
    clear = max([top] + [m.bounds[1][2] for m in near if m.bounds[1][2] - top < 3 * r])
    sc.add(name, hanger(com, top, clear, mm_per_unit, **kw), slot or list(sc.palette)[-1])
    print(f"  hanger: center of mass ({com[0]:.2f}, {com[1]:.2f}, {com[2]:.2f}); post from z {top:.2f}")
    return com


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("glb")
    a = ap.parse_args(argv)
    from golem.printcheck import ZUP_TO_YUP, _slot_parts
    glb = Path(a.glb)
    info = json.loads(glb.with_name(glb.name.split(".")[0] + ".scene.json").read_text())
    parts = _slot_parts(glb)
    com, vol = center_of_mass({s: [m for _, m in parts.get(s, [])] for s in info["palette"]})
    k = info.get("mm_per_unit") or 1.0
    print(f"center of mass: ({com[0]:.3f}, {com[1]:.3f}, {com[2]:.3f}) {info.get('unit', 'units')}, "
          f"volume {vol * k ** 3 / 1000:.1f} cm3")


if __name__ == "__main__":
    main()
