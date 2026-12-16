"""What each extrusion prints on: for every layer, the feature of the layer below under each
sampled point of one tool's extrusions, or AIR when nothing is within 0.35 mm.

  python3 -I support_audit.py <plate.gcode> <tool> <zmax> [--min-air PCT] [--where]

<tool> is the G-code tool (T0, T1, ...). --min-air prints only layers with at least that share of
AIR; --where adds the most common features and 10 mm bed cells of the AIR points. Bridges and the
edge of an overhang show as AIR too, so read the feature names before calling a layer unsupported.
"""
import math
import re
import sys
from collections import Counter, defaultdict

args = [a for a in sys.argv[1:] if not a.startswith("--")]
path, tool, zmax = args[0], args[1], float(args[2])
min_air = float(sys.argv[sys.argv.index("--min-air") + 1]) if "--min-air" in sys.argv else 0.0
if "--min-air" in sys.argv:
    args.remove(sys.argv[sys.argv.index("--min-air") + 1])
where = "--where" in sys.argv

layers = defaultdict(list)
z = feat = t = None
x = y = 0.0
for line in open(path, errors="ignore"):
    if line.startswith("; Z_HEIGHT:"):
        z = round(float(line.split(":")[1]), 2)
        if z > zmax + 0.01:
            break
    elif line.startswith("; FEATURE:"):
        feat = line.split(":", 1)[1].strip()
    elif re.match(r"^T\d+", line):
        t = line.split()[0]
    elif line.startswith(("G1 ", "G0 ", "G2 ", "G3 ")):
        mx, my, me = (re.search(k + r"([-\d.]+)", line) for k in "XYE")
        nx = float(mx.group(1)) if mx else x
        ny = float(my.group(1)) if my else y
        if me and float(me.group(1)) > 0 and z is not None and feat not in ("Prime tower", "Custom"):
            n = max(1, int(math.hypot(nx - x, ny - y) / 0.3))
            for i in range(n + 1):
                layers[z].append((x + (nx - x) * i / n, y + (ny - y) * i / n, feat, t))
        x, y = nx, ny


def grid(pts):
    g = defaultdict(list)
    for p in pts:
        g[(int(p[0] / 0.5), int(p[1] / 0.5))].append(p)
    return g


zs = sorted(layers)
for i in range(1, len(zs)):
    mine = [p for p in layers[zs[i]] if p[3] == tool]
    if not mine:
        continue
    below = grid(layers[zs[i - 1]])
    c, air = Counter(), []
    for px, py, f, _ in mine:
        best = None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for q in below.get((int(px / 0.5) + dx, int(py / 0.5) + dy), []):
                    d = math.hypot(q[0] - px, q[1] - py)
                    if d < 0.35 and (best is None or d < best[0]):
                        best = (d, q[2])
        c[best[1] if best else "AIR"] += 1
        if not best:
            air.append((px, py, f))
    tot = sum(c.values())
    if 100 * c["AIR"] / tot < min_air:
        continue
    print(f"z {zs[i]:.2f}: {tot} pts; " + ", ".join(f"{k} {100 * v / tot:.0f}%" for k, v in c.most_common(5)))
    if where and air:
        print("    air by feature:", Counter(a[2] for a in air).most_common(3))
        print("    air by 10 mm cell:", Counter((int(a[0] // 10 * 10), int(a[1] // 10 * 10)) for a in air).most_common(6))
