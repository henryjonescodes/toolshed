"""Gridfinity parts on top of cq-gridfinity: compartment bins with a Cullenect label socket on a
rail, two-color Cullenect labels from gflabel, stacking trays, handle bins and edited baseplates.

    from golem.gridfinity import compartment_bin, label_strip, to_mesh
    b = compartment_bin(2, 2, 7, [["M3x6", "M3x8", "M3x12"], ["M3x16", "#nut", "#washer"]])
    b.shape                      # CadQuery workplane, centered on XY, z from 0
    base, text = label_strip(b)  # print face up: base white, text black

Rows run front to back along Y, compartments left to right along X, and a row may give
(label, weight) pairs to size its compartments. rail="center" puts a label rail between two rows,
rail="back" a label ledge on the back wall over one row. A label cell "#nut", "#washer",
"#lockwasher" or "#magnet" prints gflabel's icon; any other gflabel fragment ("{bolt(12)}") passes through. Rails and labels stop 2 mm under the
bin's 7u line, so a bin stacked on top seats in the lip without touching them.

Command line, one bin and its label:

    python -m golem.gridfinity bin 2x2x7 --rows "M3x16,Nuts,Washers/M3x6,M3x8,M3x12" --out bins --name m3
"""
import math
import os
import sys
from dataclasses import dataclass, field

import cadquery as cq
from cqgridfinity import GRHU, GRU, GridfinityBaseplate, GridfinityBox

FLOOR_Z = 7.0          # interior floor of a standard bin
LITE_FLOOR_Z = 0.75    # interior floor of a lite_style bin
BIN_TOP = 3.8          # a bin's rim stands this far above 7 mm per unit
CLEAR_LIP = 2.0        # rails and labels stay this far under the 7u line (stacked feet reach down to it)
DIV_T = 1.2            # divider wall
RAIL_W = 14.0          # label rail (center) or ledge (back) top width
# Cullenect v2 socket, as Gridfinity Extended cuts it: a rounded pocket with a rib along each long
# edge that snaps into the label's side groove. Labels come from gflabel's cullenect base.
SOCKET_H, SOCKET_D, SOCKET_R = 11.3, 1.5, 0.5
SOCKET_SHORT = 5.7     # socket length is the bin's grid length minus this
RIB_W, RIB_H, RIB_Z = 0.2, 0.4, 0.2
LABEL_T = 1.2          # Cullenect v2 label thickness; it sits SOCKET_D - LABEL_T under the rail top
LABEL_H = 11.0
TEXT_DEPTH = 0.4       # art inlay depth from the label face
FONT = "/System/Library/Fonts/Supplemental/DIN Alternate Bold.ttf"


def _font():
    return FONT if os.path.exists(FONT) else "/System/Library/Fonts/Supplemental/Arial Bold.ttf"

def _box(x0, x1, y0, y1, z0, z1):
    return cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))


def _yz_prism(points, x0, x1):
    """Extrude a YZ polygon along X from x0 to x1."""
    return (cq.Workplane("YZ").polyline(points).close().extrude(x1 - x0).translate((x0, 0, 0)))


def flush_height(lower=7, upper=7, tray_t=15.0):
    """Height units for a tall bin level with a lower bin + tray + upper bin stack."""
    top = lower * 7 + tray_t - 0.25 - 4.65 + upper * 7 + BIN_TOP
    return (top - BIN_TOP) / 7


# ---------- compartment bins ----------

@dataclass
class Bin:
    L: int
    W: int
    H: int
    rows: list            # [[(label, weight), ...], ...] front to back
    rail: str
    tag: str = ""         # the bin's family, printed as the label's dark tab (style "tab")
    shape: object = None
    inner: tuple = (0, 0)
    pocket: dict = field(default_factory=dict)   # x0, x1, yc, z_top, lines: [(y, [(x, w, text), ...]), ...]


def _norm_rows(rows):
    out = []
    for r in rows:
        out.append([(c, 1.0) if isinstance(c, str) else (c[0], float(c[1])) for c in r])
    return out


def _spans(lo, hi, weights, wall):
    """Split lo..hi into spans by weight with walls between; returns [(a, b)]."""
    usable = hi - lo - wall * (len(weights) - 1)
    tot, x, out = sum(weights), lo, []
    for w in weights:
        a = x
        x += usable * w / tot
        out.append((a, x))
        x += wall
    return out


def compartment_bin(L, W, H, rows, rail="center", lite=False, wall=None, scoops=False, tag=""):
    """L x W x H bin (grid units, L along X) with compartments and a label rail.

    rows: front to back, each a list of labels or (label, weight). rail: "center" (exactly two
    rows), "back" (one row, ledge on the back wall) or None."""
    rows = _norm_rows(rows)
    if rail == "center" and len(rows) != 2:
        raise ValueError("a center rail needs exactly two rows")
    if rail == "back" and len(rows) != 1:
        raise ValueError("a back ledge takes one row")
    gb = GridfinityBox(L, W, H, lite_style=lite)
    if wall:
        gb.wall_th = wall
    shell = gb.render()
    wt = gb.wall_th
    ox, oy = (L * GRU - 0.5) / 2, (W * GRU - 0.5) / 2
    ix, iy = ox - wt, oy - wt
    floor = LITE_FLOOR_Z if lite else FLOOR_Z
    zt = H * GRHU - CLEAR_LIP
    ins = []
    # row bands along Y
    rw = RAIL_W
    if rail == "center":
        hw = rw / 2
        bands = [(-iy - 0.3, -hw + 2), (hw - 2, iy + 0.3)]   # dividers run into the rail: no shared edges
        drop = (rw - DIV_T) / 2
        ins.append(_yz_prism([(-hw, zt), (hw, zt), (DIV_T / 2, zt - drop), (DIV_T / 2, floor - 0.1),
                              (-DIV_T / 2, floor - 0.1), (-DIV_T / 2, zt - drop)], -ix - 0.3, ix + 0.3))
        yc = 0.0
    elif rail == "back":
        y0 = iy - rw
        bands = [(-iy - 0.3, y0 + 2)]
        face = 4.0
        ins.append(_yz_prism([(y0, zt), (iy + 0.3, zt), (iy + 0.3, zt - face - rw - 0.3),
                              (y0, zt - face)], -ix - 0.3, ix + 0.3))
        yc = y0 + rw / 2
    else:
        bands = _spans(-iy - 0.3, iy + 0.3, [1.0] * len(rows), DIV_T)
        yc = None
        for (a, b), (c, d) in zip(bands, bands[1:]):
            ins.append(_box(-ix - 0.3, ix + 0.3, b, c, floor - 0.1, zt))
    lines = []
    for (ya, yb), row in zip(bands, rows):
        spans = _spans(-ix - 0.3, ix + 0.3, [w for _, w in row], DIV_T)
        for (a, b), (c, d) in zip(spans, spans[1:]):
            ins.append(_box(b, c, ya, yb, floor - 0.1, zt))
        lines.append([((a + b) / 2, b - a, t) for (a, b), (t, _) in zip(spans, row)])
    if ins:
        solid = ins[0]
        for s in ins[1:]:
            solid = solid.union(s)
        keep = (cq.Workplane("XY").box(2 * ox - 1.0, 2 * oy - 1.0, zt + 1 - floor + 0.2, centered=(True, True, False))
                .edges("|Z").fillet(3.25).translate((0, 0, floor - 0.2)))   # inside the walls, above the feet
        shell = shell.union(solid.intersect(keep))
    b = Bin(L, W, H, rows, rail, tag, shell, (ix, iy))
    if yc is not None:
        sl, h, z0 = L * GRU - SOCKET_SHORT, SOCKET_H / 2, zt - SOCKET_D
        cut = (cq.Workplane("XY").box(sl, SOCKET_H, SOCKET_D + 1, centered=(True, True, False))
               .edges("|Z").fillet(SOCKET_R).translate((0, yc, z0)))
        for y in (yc - h, yc + h - RIB_W):
            cut = cut.cut(_box(-sl / 2, sl / 2, y, y + RIB_W, z0 + RIB_Z, z0 + RIB_Z + RIB_H))
        b.shape = b.shape.cut(cut)
        ys = [LABEL_H / 4, -LABEL_H / 4] if rail == "center" else [0.0]
        b.pocket = dict(yc=yc, z_top=zt, lines=list(zip(ys, list(reversed(lines)))))   # back row first
    return b


def _text(txt, cap, fit_w, z0, depth, max_h=None):
    """Centered text solid, cap height `cap`, no wider than fit_w. When fitting would shrink it
    below 3/4 of cap and max_h has room for two lines, it wraps at the first 'x' or space."""
    fp = _font()
    if max_h and max_h >= 2 * cap * 0.8 + 1.0:
        probe = cq.Workplane("XY").text(txt, cap / 0.72, depth, fontPath=fp).val().BoundingBox()
        cut = next((i for i, ch in enumerate(txt) if ch in " x" and 0 < i < len(txt) - 1), None)
        if probe.xlen > fit_w / 0.75 and cut is not None:
            a, b2 = txt[:cut].strip(), txt[cut:].strip()
            c2 = cap * 0.8
            top = _text(a, c2, fit_w, z0, depth).translate((0, c2 / 2 + 0.6, 0))
            return top.union(_text(b2, c2, fit_w, z0, depth).translate((0, -c2 / 2 - 0.6, 0)))
    t = cq.Workplane("XY").text(txt, cap / 0.72, depth, fontPath=fp, halign="center", valign="center")
    bb = t.val().BoundingBox()
    if bb.xlen > fit_w:
        t = cq.Workplane("XY").text(txt, cap / 0.72 * fit_w / bb.xlen, depth, fontPath=fp,
                                    halign="center", valign="center")
        bb = t.val().BoundingBox()
    return t.translate((-(bb.xmin + bb.xmax) / 2, -(bb.ymin + bb.ymax) / 2, z0 - bb.zmin))


ICONS = ("#nut", "#washer")
TAB_W = 10.0      # dark tab at the left end of a style "tab" label
RULE = 0.8        # cell rule width: two lines at a 0.4 mm nozzle


def _icon(kind, size, z0, depth):
    """Nut (hexagon with a round hole) or washer (disc with a hole), `size` across, centered.
    Solid shapes with one hole read at the 4 mm a two-row label leaves them."""
    wp = cq.Workplane("XY").workplane(offset=z0)
    if kind == "#nut":
        d = size / math.cos(math.pi / 6)
        return wp.polygon(6, d).extrude(depth).cut(wp.circle(size * 0.27).extrude(depth))
    return wp.circle(size / 2).extrude(depth).cut(wp.circle(size * 0.2).extrude(depth))


def _tab_art(b, L, Wd, cx0):
    """Style "tab": a dark tab with the bin's tag knocked out, rules between cells, and a big
    value or icon per cell. Returns the dark (text-filament) solid in label coordinates."""
    p = b.pocket
    z0, d = LABEL_T - TEXT_DEPTH, TEXT_DEPTH + 0.2
    two = len(p["lines"]) == 2
    half = Wd / 2
    cell_h = (Wd - (RULE if two else 0)) / (2 if two else 1)
    cap = min(cell_h - 1.6, 7.0)
    tag_cap = min(6.0, Wd - 4)
    tab_w = 0.0
    if b.tag:   # the tab grows to fit its tag at full size
        tw = cq.Workplane("XY").text(b.tag, tag_cap / 0.72, 1, fontPath=_font()).val().BoundingBox().xlen
        tab_w = max(TAB_W, tw + 3.0)
    left, right = -L / 2 + tab_w, L / 2
    # cells sit over their compartments; when the tab would hide most of the first one, every
    # cell slides right in proportion so all of them fit between the tab and the end
    first = min((x - w / 2 - cx0, w) for _, row in p["lines"] for x, w, _ in row)
    squeeze = b.tag and (first[0] + first[1] - left) < 0.6 * first[1]
    sx = (lambda x: left + (x + L / 2) * (right - left) / L) if squeeze else (lambda x: x)
    sw = (right - left) / L if squeeze else 1.0
    dark = _box(-L / 2, left, -half, half, z0, z0 + d) if b.tag else None
    if b.tag:
        dark = dark.cut(_text(b.tag, tag_cap, tab_w - 2.0, z0, d).translate((-L / 2 + tab_w / 2, 0, 0)))
    add = lambda g: g if dark is None else dark.union(g)
    if two:
        dark = add(_box(left, right, -RULE / 2, RULE / 2, z0, z0 + d))
    for k, (y, row) in enumerate(p["lines"]):
        ylo, yhi = ((RULE / 2, half) if k == 0 else (-half, -RULE / 2)) if two else (-half, half)
        yc = (ylo + yhi) / 2
        for (x, w, _), (x2, w2, _) in zip(row, row[1:]):
            wx = sx((x + w / 2 + x2 - w2 / 2) / 2 - cx0)
            if left + 1.5 < wx < right - 1.5:
                dark = add(_box(wx - RULE / 2, wx + RULE / 2, ylo + 0.9, yhi - 0.9, z0, z0 + d))
        for x, w, t in row:
            if not t:
                continue
            a, c = max(sx(x - cx0) - w * sw / 2, left + 0.8), min(sx(x - cx0) + w * sw / 2, right - 2.0)
            if c - a < 3:
                continue
            g = (_icon(t, min(cap * 1.15, c - a - 1.5), z0, d) if t in ICONS
                 else _text(t, cap, c - a - 3.2, z0, d)).translate(((a + c) / 2, yc, 0))
            dark = add(g)
    return dark


def label_strip(b, in_place=False):
    """One two-color label per bin: a Cullenect v2 body (gflabel's own geometry, so it snaps into
    any Cullenect socket) with the art inlaid in its face. Returns (base, text) build123d solids.

    The art: the bin's tag knocked out of a dark tab at the left, rules on the compartment walls,
    and a big value per cell, or an icon for "#nut" and "#washer". Printed face up, text on top for
    a second filament; in_place seats it in the bin for previews."""
    import build123d as bd
    from gflabel.bases.cullenect import _body_v200
    from gflabel.util import unit_registry
    p = b.pocket
    if not p:
        raise ValueError("this bin has no label socket")
    body, area = _body_v200(unit_registry.Quantity(b.L, "u"), LABEL_H)
    body = body.moved(bd.Location((0, 0, LABEL_T)))   # face at LABEL_T, back at 0
    L = area.X
    dark = _tab_art(b, L, LABEL_H, 0.0)
    base, text = body, None
    if dark is not None:
        text = bd.Part(dark.val().wrapped) & body
        base = body - text
    mv = bd.Location((0, p["yc"], p["z_top"] - SOCKET_D)) if in_place else bd.Location((0, 0, 0))
    return base.moved(mv), (text.moved(mv) if text is not None else None)


# ---------- generators pulled from the drawer project ----------

def light_bin(L, W, H, wall=0.8, **kw):
    """Hollow base and thin walls: about a third less filament than the standard bin."""
    box = GridfinityBox(L, W, H, lite_style=True, **kw)
    box.wall_th = wall
    return box.render()


def stack_tray(L=2, W=2, top=11.5, foot_pocket=30.0, foot_pocket_h=3.5):
    """Lift-out tray: bin feet underneath that seat in the lips of the layer below, a solid
    core, and baseplate pockets on top for the upper layer."""
    tray = GridfinityBox(L, W, 2, solid=True, no_lip=True).render()
    tray = tray.intersect(cq.Workplane("XY").box(L * GRU, W * GRU, top, centered=(True, True, False)))
    plate = GridfinityBaseplate(L, W).render()
    pb = plate.val().BoundingBox()
    block = cq.Workplane("XY").box(L * GRU, W * GRU, pb.zlen, centered=(True, True, False))
    pockets = block.cut(plate.translate((-(pb.xmin + pb.xmax) / 2, -(pb.ymin + pb.ymax) / 2, -pb.zmin)))
    tray = tray.cut(pockets.translate((0, 0, top - pb.zlen)))
    for i in range(L):
        for j in range(W):
            x, y = (i - (L - 1) / 2) * GRU, (j - (W - 1) / 2) * GRU
            tray = tray.cut(cq.Workplane("XY").center(x, y).rect(foot_pocket, foot_pocket).extrude(foot_pocket_h))
    return tray


def split_tray(L, W, split, side, handle_col=None, handle_rows=(), tray_t=15.0, tongue=4.0, clr=0.2,
               insert_d=4.0, insert_depth=5.0):
    """One piece of an L x W stacking tray cut at column `split`, for trays wider than the bed.
    The right piece carries a wedge tongue that glues into a groove in the left one; heat-set
    insert holes go under the handle cells."""
    tray = stack_tray(L, W, top=tray_t)
    xs = -L * GRU / 2 + split * GRU
    big = 2 * L * GRU
    keep = cq.Workplane("XY").box(big, big, 50, centered=(False, True, False))
    z0, z1 = 4.75 + 0.2, tray_t - 4.75 - 1.25
    if side == "left":
        piece = tray.intersect(keep.translate((xs - big, 0, -1)))
        groove = (cq.Workplane("XZ").polyline([(xs + 0.5, z0 - clr), (xs + 0.5, z1 + clr), (xs - tongue - 2 * clr, z1 + clr)])
                  .close().extrude(W * GRU, both=True))
        return piece.cut(groove)
    piece = tray.intersect(keep.translate((xs, 0, -1)))
    piece = piece.union(cq.Workplane("XZ").polyline([(xs + 0.5, z0), (xs + 0.5, z1), (xs - tongue, z1)]).close()
                        .extrude((W * GRU - 3.0) / 2, both=True))
    for j in handle_rows:
        cx, cy = (handle_col - (L - 1) / 2) * GRU, (j - (W - 1) / 2) * GRU
        for dx in (-13, 13):
            for dy in (-13, 13):
                piece = piece.cut(cq.Workplane("XY").center(cx + dx, cy + dy).circle(insert_d / 2)
                                  .extrude(insert_depth + 0.1).translate((0, 0, tray_t - 4.75 - insert_depth)))
    return piece


def handle_bin(H=7, W=1, bar=7.0, offset=8.0):
    """1 x W lipless bin with a grip bar along its top, screwed to a tray through M3 holes."""
    box = GridfinityBox(1, W, H, no_lip=True).render()
    bb = box.val().BoundingBox()
    box = box.translate((-(bb.xmin + bb.xmax) / 2, -(bb.ymin + bb.ymax) / 2, -bb.zmin))
    top = bb.zlen
    box = box.union(cq.Workplane("XY").box(bar, bb.ylen - 2, bar).edges("|Y").fillet(2.5)
                    .translate((offset, 0, top - bar / 2)))
    for cy in ((-GRU / 2, GRU / 2) if W == 2 else (-13, 13)):
        box = (box.cut(cq.Workplane("XY").center(-13, cy).circle(1.7).extrude(top))
               .cut(cq.Workplane("XY").center(-13, cy).circle(3.2).extrude(top).translate((0, 0, 4.0))))
    return box


def tailed_baseplate(L=6, W=3, tail_cells=1, tail_rows=1):
    """L x W baseplate plus tail_rows back rows only tail_cells wide at the left end."""
    plate = GridfinityBaseplate(L, W + tail_rows).render()
    bb = plate.val().BoundingBox()
    plate = plate.translate((-bb.xmin, -bb.ymin, -bb.zmin))
    gap = cq.Workplane("XY").box((L - tail_cells) * GRU, tail_rows * GRU, 20, centered=False)
    return plate.cut(gap.translate((tail_cells * GRU, W * GRU, -5)))


def back_lip(plate, width_cells, lip=4.0):
    """Solid strip along a baseplate's back edge, width_cells wide from the left: fills a drawer gap."""
    bb = plate.val().BoundingBox()
    plate = plate.translate((-bb.xmin, -bb.ymin, -bb.zmin))
    return plate.union(cq.Workplane("XY").box(width_cells * GRU, lip, bb.zlen, centered=False).translate((0, bb.ylen, 0)))


def corner_bar(plate, bar_w=60.0, depth=2 * GRU + 4.0, height=3.0):
    """Flat bar off a baseplate's back right corner that slides under something to the back wall."""
    bb = plate.val().BoundingBox()
    return plate.union(cq.Workplane("XY").box(bar_w, depth, height, centered=False)
                       .translate((bb.xmax - bar_w, bb.ymax, bb.zmin)))


# ---------- meshes for the viewer ----------

def to_mesh(shape, tol=0.05, ang=0.2):
    """CadQuery or build123d shape to a trimesh, for golem.scene."""
    import numpy as np
    import trimesh
    s = shape.val() if hasattr(shape, "val") else shape
    if hasattr(shape, "vals") and len(shape.vals()) > 1:
        s = cq.Compound.makeCompound(shape.vals())
    if not isinstance(s, cq.Shape):   # a build123d shape
        s = cq.Shape.cast(s.wrapped)
    v, f = s.tessellate(tol, ang)
    return trimesh.Trimesh(np.array([(p.x, p.y, p.z) for p in v]), np.array(f), process=True)


def preview(name, placed, out, plates=(), palette=None, hide=("baseplate",)):
    """Write <out>/<name>.glb for the golem viewer: bins with their labels seated, on baseplates.

    placed: [(key, Bin, col, row, z_units, turned)], col and row in cells from the first
    baseplate's front left corner, z_units how many 7 mm units the bin sits up (stacked).
    plates: [(L, W, col, row)]. The scene extras carry part roles for the viewer's Gridfinity
    section; roles in `hide` start hidden (a baseplate already printed and in the drawer)."""
    import numpy as np
    import trimesh
    from golem.scene import Scene
    pal = palette or {"text": "#1d1d1f", "label": "#fbfbf8", "bin": "#dcd8cf", "plate": "#8d9096"}
    roles, bins = {}, []
    sc = Scene(name, pal, unit="mm")
    for k, (L, W, col, row) in enumerate(plates):
        m = to_mesh(GridfinityBaseplate(L, W).render())
        lo, hi = m.bounds
        m.apply_translation((col * GRU - lo[0], row * GRU - lo[1], -hi[2]))
        pn = f"baseplate_{k + 1}/baseplate_{L}x{W}"
        sc.add(pn, m, "plate")
        roles[pn] = "baseplate"
    for key, b, col, row, zu, turned in placed:
        L, W = (b.W, b.L) if turned else (b.L, b.W)
        T = trimesh.transformations.rotation_matrix(np.pi / 2, (0, 0, 1)) if turned else np.eye(4)
        T = trimesh.transformations.translation_matrix(((col + L / 2) * GRU, (row + W / 2) * GRU, zu * GRHU)) @ T
        parts = [(f"{key}/{key}", b.shape, "bin", "bin")]
        if b.pocket:
            base, text = label_strip(b, in_place=True)
            parts += [(f"{key}/{key}_label", base, "label", "label"), (f"{key}/{key}_text", text, "text", "label")]
        for pn, shape, slot, role in parts:
            if shape is None:
                continue
            m = to_mesh(shape)
            m.apply_transform(T)
            sc.add(pn, m, slot)
            roles[pn] = role
        bins.append({"name": key, "size": f"{b.L}x{b.W}x{b.H}", "z_u": zu, "height_mm": round(b.H * GRHU + BIN_TOP, 2),
                     "compartments": sum(len(r) for r in b.rows), "rail": b.rail})
    sc.meta["gridfinity"] = {"roles": roles, "bins": bins, "hide": list(hide), "unit_mm": GRHU, "grid_mm": GRU}
    return sc.finish(out, mm_per_unit=1.0)


# ---------- command line ----------

def _main(argv):
    import argparse
    from golem.part import emit
    ap = argparse.ArgumentParser(prog="python -m golem.gridfinity")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bin", help="compartment bin and its label")
    b.add_argument("size", help="LxWxH in grid units, L along X")
    b.add_argument("--rows", required=True, help="rows front to back split by '/', compartments by ','; label:weight sizes one")
    b.add_argument("--rail", default="auto", choices=["auto", "center", "back", "none"])
    b.add_argument("--name", required=True)
    b.add_argument("--out", default="exports")
    b.add_argument("--lite", action="store_true")
    a = ap.parse_args(argv)
    L, W, H = (int(x) for x in a.size.lower().split("x"))
    rows = [[(c.split(":")[0], float(c.split(":")[1])) if ":" in c else c for c in r.split(",")] for r in a.rows.split("/")]
    rail = {"auto": "center" if len(rows) == 2 else "back" if len(rows) == 1 else None, "none": None}.get(a.rail, a.rail)
    bn = compartment_bin(L, W, H, rows, rail=rail, lite=a.lite)
    ps = dict(size=a.size, rows=a.rows, rail=a.rail, lite=a.lite)
    emit(bn.shape, a.name, ps, out=a.out, step=False)
    if bn.pocket:
        base, text = label_strip(bn)
        emit(base, a.name + "_label_base", ps, out=a.out, step=False, filament=1)
        if text is not None:
            emit(text, a.name + "_label_text", ps, out=a.out, step=False, filament=2)


if __name__ == "__main__":
    _main(sys.argv[1:])
