"""Lay STLs onto one plate of a Studio project, to slice them or compare variants.

    golem plate <out.3mf> <a.stl> [<b.stl> ...] --template <project.3mf> [--slot N] [--gap MM]

Each STL is centered, set on the bed and placed left to right, rows wrapping at the bed edge,
the row block centered on the plate. Settings, filaments and printer come from the template,
which is only read. --slot picks the filament slot for every part (default 1).
"""
import argparse

from golem import studio3mf as s


def bounds(v):
    xs, ys, zs = zip(*v)
    return min(xs), max(xs), min(ys), max(ys), min(zs)


def layout(sizes, bed, gap):
    """Shelf packing: (x, y) centers on a bed of `bed` mm, rows of parts left to right."""
    rows, row, w = [], [], 0.0
    for i, (sx, sy) in enumerate(sizes):
        if row and w + gap + sx > bed[0]:
            rows.append(row)
            row, w = [], 0.0
        row.append(i)
        w += (gap if len(row) > 1 else 0) + sx
    rows.append(row)
    heights = [max(sizes[i][1] for i in r) for r in rows]
    y = (bed[1] - sum(heights) - gap * (len(rows) - 1)) / 2
    out = [None] * len(sizes)
    for r, h in zip(rows, heights):
        x = (bed[0] - sum(sizes[i][0] for i in r) - gap * (len(r) - 1)) / 2
        for i in r:
            out[i] = (x + sizes[i][0] / 2, y + h / 2)
            x += sizes[i][0] + gap
        y += h + gap
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="golem plate", description=__doc__.splitlines()[0])
    ap.add_argument("out")
    ap.add_argument("stls", nargs="+")
    ap.add_argument("--template", required=True)
    ap.add_argument("--slot", type=int, default=1)
    ap.add_argument("--gap", type=float, default=3.0)
    a = ap.parse_args(argv)
    proj = s.read(a.template)
    bed = tuple(proj.bed) if getattr(proj, "bed", None) else (256.0, 256.0)
    meshes = []
    for p in a.stls:
        v, t = s.read_stl(p)
        x0, x1, y0, y1, z0 = bounds(v)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        meshes.append(([(x - cx, y - cy, z - z0) for x, y, z in v], t, (x1 - x0, y1 - y0)))
    spots = layout([m[2] for m in meshes], bed, a.gap)
    ox, oy = s.plate_origin(1, 1, bed)
    proj.plates = [{"id": 1, "name": "plate", "meta": {}}]
    proj.objects = []
    for i, ((v, t, _), (x, y), p) in enumerate(zip(meshes, spots, a.stls), 1):
        name = p.rsplit("/", 1)[-1].removesuffix(".stl")
        proj.objects.append(s.Obj(i, name, transform=s.translation(ox + x, oy + y), plate=1, filament=a.slot,
                                  parts=[s.Part(i * 10, name, a.slot, verts=v, tris=t)]))
    s.write(a.out, proj, template=a.template)
    print(f"{len(meshes)} parts -> {a.out}")


if __name__ == "__main__":
    main()
