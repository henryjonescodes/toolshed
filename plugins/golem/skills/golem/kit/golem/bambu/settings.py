"""Copy a Studio 3MF with project settings changed, for slicing variants side by side.

  python3 -I settings.py <in.3mf> <out.3mf> key=value [key=value ...]
  python3 -I settings.py <in.3mf> --show key [key ...]

A value that parses as JSON is used as JSON (a list stays a list); anything else is a string,
which is how Studio stores most numbers. A list-valued setting given a plain value has every
entry set to it, so flush_multiplier=0.6 sets both nozzles. Every zip entry is read in one
pass, since a second read of a large project can fail with "Bad magic number".
Drops any sliced G-code from the copy, so the variant has to be sliced fresh.
"""
import json
import sys
import zipfile

KEY = "Metadata/project_settings.config"


def load(path):
    with zipfile.ZipFile(path) as z:
        return [(i, z.read(i.filename)) for i in z.infolist()]


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return
    if len(argv) >= 2 and argv[1] == "--show":
        entries = dict((i.filename, d) for i, d in load(argv[0]))
        s = json.loads(entries[KEY])
        for k in argv[2:]:
            print(f"{k} = {json.dumps(s.get(k))}")
        return
    src, out, pairs = argv[0], argv[1], argv[2:]
    entries = load(src)
    s = json.loads(dict((i.filename, d) for i, d in entries)[KEY])
    for pair in pairs:
        k, v = pair.split("=", 1)
        try:
            val = json.loads(v)
            val = v if isinstance(val, (int, float)) and not isinstance(val, bool) else val
        except ValueError:
            val = v
        if k not in s:
            print(f"note: {k} is not in the template; adding it")
        if isinstance(s.get(k), list) and not isinstance(val, list):
            val = [str(val)] * len(s[k])
        print(f"{k}: {json.dumps(s.get(k))} -> {json.dumps(val)}")
        s[k] = val
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in entries:
            if info.filename.endswith(".gcode") or info.filename.endswith(".gcode.md5") or info.filename == "Metadata/slice_info.config":
                continue
            z.writestr(info.filename, json.dumps(s, indent=4) if info.filename == KEY else data)
    print(f"-> {out}")


if __name__ == "__main__":
    main(sys.argv[1:])
