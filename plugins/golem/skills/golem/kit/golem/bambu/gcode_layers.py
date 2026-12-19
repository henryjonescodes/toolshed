"""Per-layer filament use from a sliced Studio project: where the color changes and time go.

  python3 -I gcode_layers.py <sliced.3mf | plate.gcode> [--plate N] [--top K] [--by-feature]

Prints, per layer, the extrusion per filament slot (mm of filament, prime tower apart), then a
summary: layers per slot, layers where two slots share a layer, and the number of tool changes.
Tool lines in Studio G-code read `T<n> H-1`, zero-based, so T2 is filament slot 3.
On a dual-nozzle printer, a change between two slots on the same nozzle is a full filament
swap (unload, load, flush); a change to the other nozzle is fast. slice.py shows which
nozzle group each slot was given.
"""
import collections
import re
import sys
import zipfile

TOOL = re.compile(r"^T(\d+)\b")


def gcode_lines(path, plate):
    if path.endswith(".gcode"):
        return open(path).read().splitlines()
    with zipfile.ZipFile(path) as z:
        return z.read(f"Metadata/plate_{plate}.gcode").decode().splitlines()


def scan(lines):
    """{z: {(slot, feature): mm}}, tool-change count, and the slot sequence."""
    rows = collections.defaultdict(lambda: collections.defaultdict(float))
    z, tool, feat, changes, seq = 0.0, None, None, 0, []
    for line in lines:
        if line.startswith("; Z_HEIGHT:"):
            z = float(line.split(":")[1])
        elif line.startswith("; FEATURE:"):
            feat = line.split(":", 1)[1].strip()
        elif TOOL.match(line):
            t = int(TOOL.match(line).group(1)) + 1
            if t < 250 and t != tool:
                if tool is not None:
                    changes += 1
                tool = t
                seq.append((z, t))
        elif line.startswith(("G1", "G2", "G3")) and " E" in line and tool is not None:
            m = re.search(r" E([-\d.]+)", line)
            if m and float(m.group(1)) > 0:
                rows[z][(tool, feat)] += float(m.group(1))
    return rows, changes, seq


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return
    plate, top, by_feat = "1", 0, "--by-feature" in argv
    argv = [a for a in argv if a != "--by-feature"]
    if "--plate" in argv:
        i = argv.index("--plate"); plate = argv[i + 1]; del argv[i:i + 2]
    if "--top" in argv:
        i = argv.index("--top"); top = int(argv[i + 1]); del argv[i:i + 2]
    rows, changes, _ = scan(gcode_lines(argv[0], plate))
    zs = sorted(rows)
    shown = zs[-top:] if top else zs
    for z in shown:
        if by_feat:
            cells = {f"{s}:{f}": round(v, 2) for (s, f), v in sorted(rows[z].items(), key=str)}
        else:
            agg = collections.defaultdict(float)
            for (s, f), v in rows[z].items():
                if f != "Prime tower":
                    agg[s] += v
            cells = {f"slot {s}": round(v, 2) for s, v in sorted(agg.items())}
        print(f"z {z:7.2f}  {cells}")
    per_slot = collections.Counter()
    shared = 0
    for z in zs:
        slots = {s for (s, f), v in rows[z].items() if f != "Prime tower" and v > 0}
        per_slot.update(slots)
        shared += len(slots) > 1
    print(f"\n{len(zs)} layers, {shared} with more than one slot, {changes} tool changes")
    print("layers per slot: " + ", ".join(f"slot {s}: {n}" for s, n in sorted(per_slot.items())))


if __name__ == "__main__":
    main(sys.argv[1:])
