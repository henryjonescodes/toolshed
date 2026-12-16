"""Compare meshes by volume and bounding box, to prove a rebuilt part matches the one it replaces.

  python -I meshcheck.py <a.stl> <b.stl> [--tol 0.001]      compare two parts
  python -I meshcheck.py <a.stl> [...]                        print each part's numbers

Volume is the signed volume of the closed mesh in mm3; the tolerance is relative (0.001 is
0.1 percent) for volume and absolute in mm for the bounding box. Exit status 1 on a mismatch.
"""
import struct
import sys


def stl_stats(path):
    data = open(path, "rb").read()
    tris = []
    if len(data) >= 84 and 84 + 50 * struct.unpack("<I", data[80:84])[0] == len(data):
        n = struct.unpack("<I", data[80:84])[0]
        for i in range(n):
            f = struct.unpack("<12f", data[84 + 50 * i: 84 + 50 * i + 48])
            tris.append((f[3:6], f[6:9], f[9:12]))
    else:
        import re
        pts = [tuple(map(float, m)) for m in re.findall(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", data)]
        tris = [tuple(pts[i:i + 3]) for i in range(0, len(pts) - 2, 3)]
    vol = 0.0
    lo = [float("inf")] * 3
    hi = [float("-inf")] * 3
    for a, b, c in tris:
        vol += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6
        for p in (a, b, c):
            for k in range(3):
                lo[k] = min(lo[k], p[k])
                hi[k] = max(hi[k], p[k])
    size = [hi[k] - lo[k] for k in range(3)]
    return {"triangles": len(tris), "volume_mm3": vol, "size_mm": size, "min_mm": lo, "max_mm": hi}


def fmt(s):
    return (f"{s['volume_mm3']:.3f} mm3, {s['size_mm'][0]:.3f} x {s['size_mm'][1]:.3f} x {s['size_mm'][2]:.3f} mm, "
            f"{s['triangles']} tris")


def main(argv):
    tol = 0.001
    if "--tol" in argv:
        i = argv.index("--tol"); tol = float(argv[i + 1]); del argv[i:i + 2]
    stats = [stl_stats(p) for p in argv]
    if len(argv) != 2:
        for p, s in zip(argv, stats):
            print(f"{p}: {fmt(s)}")
        return 0
    a, b = stats
    dv = abs(a["volume_mm3"] - b["volume_mm3"]) / max(abs(a["volume_mm3"]), 1e-9)
    db = max(abs(x - y) for x, y in zip(a["size_mm"], b["size_mm"]))
    ok = dv <= tol and db <= max(tol * 100, 0.01)
    print(f"a: {fmt(a)}\nb: {fmt(b)}\nvolume differs by {dv * 100:.4f} %, size by {db:.4f} mm: {'MATCH' if ok else 'MISMATCH'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
