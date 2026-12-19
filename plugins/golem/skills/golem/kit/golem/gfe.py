"""Gridfinity Extended (github.com/ostat/gridfinity_extended_openscad) as golem's bin generator.

golem runs its basic cup through the OpenSCAD command line with named switches and caches each
result by its parameters. Gridfinity Extended owns the standard geometry: the base, the stacking
lip, compartment walls, the finger scoop, the efficient (light) floor, magnet holes and the label
shelf with its socket for the established printed-label systems.

    from golem.gfe import cup_mesh, SWITCHES
    m = cup_mesh(2, 2, 7, scoop="on", label="cullenect", cols=3, rows=2)   # a trimesh, mm, z from 0

The checkout lives in golem's home (vendor/gridfinity_extended_openscad, pinned by setup.sh) and
OpenSCAD is the app from the openscad@snapshot cask, or the "OpenSCAD" line in config.md.
"""
import hashlib
import json
import os
import subprocess
from pathlib import Path

HOME = Path(os.environ.get("GOLEM_HOME") or Path.home() / ".golem")
VENDOR = HOME / "vendor" / "gridfinity_extended_openscad"
CACHE = HOME / "cache" / "gfe"
OPENSCAD = "/Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD"

# golem switch: (default, choices, Gridfinity Extended parameter, value per choice or None to pass through)
SWITCHES = {
    "label": ("cullenect", ["cullenect", "pred", "gflabel", "none"], "label_style",
              {"none": "disabled"}),
    "scoop": ("on", ["on", "off"], "fingerslide", {"on": "rounded", "off": "none"}),
    "lip": ("normal", ["normal", "reduced", "minimum", "none"], "lip_style", None),
    "floor": ("standard", ["standard", "light"], "efficient_floor", {"standard": "off", "light": "on"}),
    "magnets": ("off", ["off", "on"], "enable_magnets", {"off": False, "on": True}),
    "notches": ("on", ["on", "off"], "lip_top_notches", {"off": False, "on": True}),
    "cols": (1, None, "vertical_chambers", None),
    "rows": (1, None, "horizontal_chambers", None),
}
DEFAULTS = {k: v[0] for k, v in SWITCHES.items()}

# How the viewer's editor shows a cup's params, in this order (golem.gridfinity.emit_cup)
FIELDS = {
    "scoop": {"label": "Finger scoop", "group": "Shape", "hint": "A rounded front floor for reaching in"},
    "magnets": {"label": "Magnet holes", "group": "Shape", "hint": "6.5 x 2.4 mm holes under each foot"},
    "notches": {"label": "Lip notches", "group": "Shape",
                "hint": "Blocks in the top of the lip that stop a stacked bin sliding (a Gridfinity Extended extra)"},
    "floor": {"label": "Floor", "group": "Shape", "hint": "Light is the efficient floor: about half the filament"},
    "lip": {"label": "Stacking lip", "group": "Shape",
            "hint": "Normal stacks; reduced and minimum are lower; none for a top layer"},
    # wide and deep are drawn on the compartment plan; tall is the track, in 7 mm units
    "size": {"label": "Height", "group": "Compartments", "kind": "dims", "track": 2, "unit": "u", "min": 2, "max": 24,
             "mm": [7, 3.74], "hint": "Height in 7 mm units. Drag, or click a stop"},
    "rows": {"label": "Compartments", "group": "Compartments", "kind": "cells", "ends": ["back", "front"],
             "hint": "Seen from above, back row on top. Drag a wall to resize; + adds a compartment"},
    "label": {"label": "Socket", "group": "Label", "advanced": True,
              "hint": "Cullenect: the label snaps onto ribs in the socket. None: no shelf"},
    "tag": {"label": "Tag", "group": "Label", "advanced": True, "placeholder": "None", "hint": "Printed in the label's dark tab"},
}
CHOICES = {k: v[1] for k, v in SWITCHES.items() if v[1]}
CHOICES["label"] = ["cullenect", "none"]   # the sockets golem makes labels for


def _openscad():
    from golem.scene import _config_value
    return _config_value("OpenSCAD") or OPENSCAD


def _literal(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, (list, tuple)):
        return "[" + ",".join(_literal(x) for x in v) + "]"
    return json.dumps(str(v))


def gfe_params(L, W, H, **switches):
    """The basic cup's parameters for a golem switch set. Unknown switch names pass through as
    Gridfinity Extended parameters, so any of its options can be set."""
    p = {"width": [L, 0], "depth": [W, 0], "height": [H, 0], "label_position": "center"}
    for k, v in {**DEFAULTS, **switches}.items():
        if k in SWITCHES:
            _, choices, name, table = SWITCHES[k]
            if choices and str(v) not in choices:
                raise ValueError(f"{k}={v}: choose one of {choices}")
            p[name] = table.get(str(v), str(v)) if table else (int(v) if choices is None else str(v))
        else:
            p[k] = v
    return p


def render(scad, params, out):
    """Run one Gridfinity Extended file with these parameters into an STL."""
    if not VENDOR.is_dir():
        raise SystemExit(f"Gridfinity Extended is not in {VENDOR}; run golem's setup.sh")
    args = [_openscad(), "--backend=manifold", "-o", str(out)]
    for k, v in params.items():
        args += ["-D", f"{k}={_literal(v)}"]
    done = subprocess.run(args + [str(VENDOR / scad)], capture_output=True, text=True)
    if done.returncode or not Path(out).exists():
        raise RuntimeError(f"OpenSCAD failed on {scad}:\n{done.stderr[-1500:]}")
    return Path(out)


def cup_mesh(L, W, H, **switches):
    """The cup as a trimesh in mm, centered on XY with its base at z 0. Cached by parameters."""
    import trimesh
    params = gfe_params(L, W, H, **switches)
    key = hashlib.sha1(json.dumps([_version(), params], sort_keys=True).encode()).hexdigest()[:16]
    CACHE.mkdir(parents=True, exist_ok=True)
    stl = CACHE / f"cup_{L}x{W}x{H}_{key}.stl"
    if not stl.exists():
        render("gridfinity_basic_cup.scad", params, stl.with_suffix(f".{os.getpid()}.stl")).replace(stl)
    m = trimesh.load(stl, process=True)
    lo, hi = m.bounds
    m.apply_translation((-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]))
    return m


def _version():
    head = VENDOR / ".git" / "HEAD"
    return head.read_text().strip() if head.exists() else "unknown"


def label_socket(m):
    """Where the cup's label socket is: {xc, yc, floor, x_len} from its geometry, None without one.

    The socket floor is the lowest upward face on the back half within 8 mm of the rim."""
    import numpy as np
    top = m.bounds[1][2]
    n, c, a = m.face_normals, m.triangles_center, m.area_faces
    up = (n[:, 2] > 0.99) & (c[:, 1] > 0) & (c[:, 2] > top - 8) & (c[:, 2] < top - 3.5)
    if not up.any():
        return None
    zs = np.round(c[up, 2], 2)
    levels = sorted(set(zs))
    for z in levels:   # the lowest level with real area, past rib tops and slivers
        sel = up & (np.abs(c[:, 2] - z) < 0.01)
        if a[sel].sum() > 50:
            v = m.triangles[sel].reshape(-1, 3)
            return {"xc": float((v[:, 0].min() + v[:, 0].max()) / 2),
                    "yc": float((v[:, 1].min() + v[:, 1].max()) / 2), "floor": float(z),
                    "x_len": float(v[:, 0].max() - v[:, 0].min())}
    return None
