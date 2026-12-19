"""Top-down picture of which filament really ends up on top, from the sliced G-code alone.

  <python with numpy and matplotlib> -I gcode_topview.py <sliced.3mf | plate.gcode> <out.png>
      [--plate N] [--box x0,y0,x1,y1] [--zmax Z] [--colors 3=#3F8E43,5=#FFFFFF]

Use it to settle whether something in Studio's preview is plastic or a display marker. Seam
markers are drawn as light dots and read as white plastic; they never appear here, because
only extrusion moves are drawn. Colors default to the project's filament colors when the input
is a 3MF. --box limits the drawing to a bed region in mm; without it the extents of the
extrusion are used. --zmax drops layers above that height, so --zmax 0.5 shows the first
layers alone, which is where inlaid text breaks up. Prime tower moves are left out.
"""
import json
import math
import re
import sys
import zipfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

RES = 0.05   # mm per pixel
BEAD = 4     # pixel radius painted around each extrusion point, about a 0.4 mm line


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return
    plate, box, colors, zmax = "1", None, {}, None
    for flag in ("--plate", "--box", "--zmax", "--colors"):
        if flag in argv:
            i = argv.index(flag); val = argv[i + 1]; del argv[i:i + 2]
            if flag == "--plate":
                plate = val
            elif flag == "--box":
                box = tuple(map(float, val.split(",")))
            elif flag == "--zmax":
                zmax = float(val)
            else:
                colors = {int(k): v for k, v in (p.split("=") for p in val.split(","))}
    src, out = argv[0], argv[1]
    if src.endswith(".gcode"):
        lines = open(src).read().splitlines()
    else:
        with zipfile.ZipFile(src) as z:
            lines = z.read(f"Metadata/plate_{plate}.gcode").decode().splitlines()
            proj = json.loads(z.read("Metadata/project_settings.config"))
        for i, c in enumerate(proj.get("filament_colour", []), start=1):
            colors.setdefault(i, c)
    moves, z, tool, feat, x, y = [], 0.0, None, None, 0.0, 0.0
    for line in lines:
        if line.startswith("; filament: ") and tool is None:
            tool = int(line.split(":")[1].split(",")[0])  # a one-filament plate has no T line
        elif line.startswith("; Z_HEIGHT:"):
            z = float(line.split(":")[1])
        elif line.startswith("; FEATURE:"):
            feat = line.split(":", 1)[1].strip()
        elif re.match(r"^T\d+\b", line):
            t = int(re.match(r"^T(\d+)", line).group(1)) + 1
            tool = t if t < 250 else tool
        elif line.startswith(("G0", "G1")):
            mx, my, me = re.search(r"X([-\d.]+)", line), re.search(r"Y([-\d.]+)", line), re.search(r" E([-\d.]+)", line)
            nx, ny = (float(mx.group(1)) if mx else x), (float(my.group(1)) if my else y)
            if me and float(me.group(1)) > 0 and tool and feat not in (None, "Prime tower") and (mx or my) and (zmax is None or z <= zmax + 1e-6):
                moves.append((x, y, nx, ny, z, tool))
            x, y = nx, ny
    if not moves:
        sys.exit("no extrusion moves found")
    if not box:
        xs = [m[0] for m in moves] + [m[2] for m in moves]
        ys = [m[1] for m in moves] + [m[3] for m in moves]
        box = (min(xs) - 1, min(ys) - 1, max(xs) + 1, max(ys) + 1)
    x0, y0, x1, y1 = box
    w, h = int((x1 - x0) / RES), int((y1 - y0) / RES)
    top = np.full((h, w), -1.0)
    slot = np.zeros((h, w), dtype=int)
    disk = [(a, b) for a in range(-BEAD, BEAD + 1) for b in range(-BEAD, BEAD + 1) if a * a + b * b <= BEAD * BEAD]
    for ax, ay, bx, by, mz, t in moves:
        if not (x0 <= bx <= x1 and y0 <= by <= y1):
            continue
        n = max(1, int(math.hypot(bx - ax, by - ay) / RES))
        for k in range(n + 1):
            i = int((ay + (by - ay) * k / n - y0) / RES)
            j = int((ax + (bx - ax) * k / n - x0) / RES)
            for a, b in disk:
                r, c = i + a, j + b
                if 0 <= r < h and 0 <= c < w and mz >= top[r, c]:
                    top[r, c], slot[r, c] = mz, t
    img = np.full((h, w, 3), 0.25)
    for t in set(slot.flatten()) - {0}:
        hexc = colors.get(t, "#FF00FF").lstrip("#")
        img[slot == t] = [int(hexc[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    filled = top >= 0
    if filled.any():
        lo, span = top[filled].min(), np.ptp(top[filled]) or 1.0
        img[filled] *= np.clip(0.55 + 0.45 * (top[filled] - lo) / span, 0, 1)[:, None]
    plt.figure(figsize=(10, 10 * h / w))
    plt.imshow(img[::-1], extent=(x0, x1, y0, y1))
    plt.axis("off")
    plt.savefig(out, dpi=130, bbox_inches="tight")
    print(f"{len(moves)} extrusion moves, slots {sorted(set(m[5] for m in moves))} -> {out}")


if __name__ == "__main__":
    main(sys.argv[1:])
