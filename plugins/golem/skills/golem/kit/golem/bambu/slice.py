"""Slice a Bambu Studio 3MF with the Studio CLI and report each plate.

  python3 -I slice.py <in.3mf> [<out.3mf>] [--plate N] [--studio PATH] [--json]

Paths are made absolute: the CLI fails with "Unable to open the file ...tmp" on a relative
output. The report per plate: time, grams, and per filament the grams, the nozzle it was
grouped on and the load and unload seconds, which is where shared-nozzle swaps show up.
"""
import json
import os
import re
import subprocess
import sys
import zipfile

STUDIO = "/Applications/BambuStudio.app/Contents/MacOS/BambuStudio"


def report(sliced):
    with zipfile.ZipFile(sliced) as z:
        info = z.read("Metadata/slice_info.config").decode()
    plates = []
    for block in re.findall(r"<plate>(.*?)</plate>", info, re.S):
        meta = dict(re.findall(r'<metadata key="([^"]+)" value="([^"]*)"', block))
        fils = []
        for attrs in re.findall(r"<filament ([^>]*)/>", block):
            a = dict(re.findall(r'(\w+)="([^"]*)"', attrs))
            fils.append({"slot": int(a["id"]), "colour": a.get("color"), "type": a.get("type"),
                         "grams": float(a.get("used_g", 0)), "nozzle_group": a.get("group_id"),
                         "load_s": float(a.get("total_load_time", 0)), "unload_s": float(a.get("total_unload_time", 0))})
        warnings = re.findall(r'<warning msg="([^"]*)"', block)
        plates.append({"plate": int(meta.get("index", 0)), "seconds": int(float(meta.get("prediction", 0))),
                       "grams": float(meta.get("weight", 0)), "filaments": fils, "warnings": warnings})
    return plates


def fmt(sec):
    h, m = divmod(round(sec / 60), 60)
    return f"{h} h {m:02d} min" if h else f"{m} min"


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return
    as_json = "--json" in argv
    argv = [a for a in argv if a != "--json"]
    plate, studio = "0", STUDIO
    if "--plate" in argv:
        i = argv.index("--plate"); plate = argv[i + 1]; del argv[i:i + 2]
    if "--studio" in argv:
        i = argv.index("--studio"); studio = argv[i + 1]; del argv[i:i + 2]
    src = os.path.abspath(argv[0])
    out = os.path.abspath(argv[1]) if len(argv) > 1 else src[:-4] + "_sliced.3mf"
    log = out[:-4] + ".log"
    with open(log, "w") as f:
        # Studio writes result.json into its working folder, so run it beside the output
        rc = subprocess.run([studio, "--slice", plate, "--export-3mf", out, src], stdout=f, stderr=subprocess.STDOUT,
                            cwd=os.path.dirname(out)).returncode
    if not os.path.exists(out):
        tail = open(log).read().splitlines()[-15:]
        sys.exit(f"slice failed (exit {rc}), no {out}. Log {log} ends:\n" + "\n".join(tail))
    plates = report(out)
    if as_json:
        print(json.dumps({"sliced": out, "plates": plates}, indent=1))
        return
    print(f"sliced -> {out}")
    for p in plates:
        print(f"plate {p['plate']}: {fmt(p['seconds'])} ({p['seconds']} s), {p['grams']} g")
        for f in p["filaments"]:
            print(f"  slot {f['slot']} {f['type']} {f['colour']}: {f['grams']} g, nozzle group {f['nozzle_group']}, "
                  f"load {f['load_s']:.0f} s, unload {f['unload_s']:.0f} s")
        for w in p["warnings"]:
            print(f"  warning: {w}")


if __name__ == "__main__":
    main(sys.argv[1:])
