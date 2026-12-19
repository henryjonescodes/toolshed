"""Carry each designer's print settings onto their own objects of a combined plate.

  python3 -I designer.py show <source.3mf> [...]
  python3 -I designer.py apply <plate.3mf> <out.3mf> <source.3mf> [...] [--all] [--map OBJECT=SOURCE]

A downloaded 3MF records what its designer changed from the stock process in
different_settings_to_system[0], and per-object changes as object metadata. "Import geometry
only" drops all of it, and a 3MF opened as the project spreads its settings to every object
imported later. `show` lists those settings per source. `apply` writes them as per-object
settings on the plate objects that came from each source, matched by object name (Studio keeps
it on import) or by --map, so the plate's own process stays stock.

Settings are grouped:
  part      infill, walls, shells, supports, brim, seams, ironing: applied
  machine   speeds, accelerations, cooling, temperatures: tuned for the designer's printer,
            listed and applied only with --all
  plate     layer height, prime tower, sequence, filaments, printer: never applied per object,
            listed for a decision
A setting the plate object already has is kept and reported.
"""
import json
import re
import sys
import zipfile

PROJECT = "Metadata/project_settings.config"
MODEL = "Metadata/model_settings.config"
OBJECT_META_SKIP = {"name", "extruder", "face_count", "source_file", "source_object_id",
                    "source_volume_id", "source_offset_x", "source_offset_y", "source_offset_z",
                    "matrix", "backup_id"}
MACHINE = re.compile(r"speed|accel|jerk|fan|cool|temperature|_time$|slow_down|flow_ratio|pressure_advance")
PLATE = re.compile(r"^(layer_height|initial_layer_print_height|enable_prime_tower|prime_tower|wipe_tower|"
                   r"print_sequence|timelapse|spiral_mode|filament|nozzle|printer|curr_bed_type|"
                   r"first_layer|other_layers|print_flow_ratio|default_print_profile|inherits|"
                   r"print_settings_id|compatible|different_settings|independent_support_layer_height)")


def group(key):
    if PLATE.search(key):
        return "plate"
    if MACHINE.search(key):
        return "machine"
    return "part"


def read(path):
    with zipfile.ZipFile(path) as z:
        return [(i, z.read(i.filename)) for i in z.infolist()]


def objects(model_xml):
    """(name, object block span, its own metadata) for each top-level object."""
    out = []
    for m in re.finditer(r'<object id="\d+">.*?</object>', model_xml, re.S):
        block = m.group(0)
        head = block.split("<part", 1)[0]
        meta = dict(re.findall(r'<metadata key="([^"]+)" value="([^"]*)"/>', head))
        out.append((meta.get("name", ""), m.span(), meta))
    return out


def designer_settings(path):
    """{object name: {key: value}} for one source, process diffs merged under each object's own."""
    files = {i.filename: d for i, d in read(path)}
    proj = json.loads(files[PROJECT]) if PROJECT in files else {}
    diffs = (proj.get("different_settings_to_system") or [""])[0]
    process = {}
    for key in filter(None, diffs.split(";")):
        val = proj.get(key)
        if isinstance(val, list):
            val = val[0] if len(set(map(str, val))) == 1 else None
        if val is not None:
            process[key] = str(val)
    per_object = {}
    model = files.get(MODEL, b"").decode()
    for name, _, meta in objects(model):
        own = {k: v for k, v in meta.items() if k not in OBJECT_META_SKIP}
        per_object[name] = {**process, **own}
    return proj, per_object


def show(paths):
    for path in paths:
        proj, per_object = designer_settings(path)
        print(f"== {path}")
        print(f"   made for {proj.get('printer_settings_id')}, process {proj.get('print_settings_id')}")
        for name, settings in per_object.items():
            print(f"   object {name}")
            for g in ("part", "machine", "plate"):
                items = {k: v for k, v in settings.items() if group(k) == g}
                if items:
                    print(f"     {g:7s} " + ", ".join(f"{k}={v}" for k, v in sorted(items.items())))


def apply(plate, out, sources, include_machine, mapping):
    wanted = {}
    for path in sources:
        _, per_object = designer_settings(path)
        for name, settings in per_object.items():
            wanted.setdefault(name, settings)
    for obj_name, src in mapping.items():
        _, per_object = designer_settings(src)
        wanted[obj_name] = next(iter(per_object.values()), {})
    entries = read(plate)
    files = {i.filename: d for i, d in entries}
    proj = json.loads(files[PROJECT])
    model = files[MODEL].decode()
    pieces, last, touched = [], 0, 0
    for name, (start, end), meta in objects(model):
        block = model[start:end]
        settings = wanted.get(name)
        added = []
        for key, val in sorted((settings or {}).items()):
            g = group(key)
            if g == "plate" or (g == "machine" and not include_machine):
                continue
            stock = proj.get(key)
            stock = stock[0] if isinstance(stock, list) and stock else stock
            if key in meta:
                if meta[key] != val:
                    print(f"   kept {name}: {key}={meta[key]} (designer: {val})")
                continue
            if stock is not None and str(stock) == val:
                continue
            added.append((key, val))
        if added:
            xml = "".join(f'\n    <metadata key="{k}" value="{v}"/>' for k, v in added)
            block = re.sub(r'(<metadata key="name" value="[^"]*"/>)', lambda m: m.group(1) + xml, block, count=1)
            touched += 1
            print(f"   {name}: " + ", ".join(f"{k}={v}" for k, v in added))
        pieces.append(model[last:start] + block)
        last = end
    pieces.append(model[last:])
    new_model = "".join(pieces)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in entries:
            if info.filename.endswith((".gcode", ".gcode.md5")) or info.filename == "Metadata/slice_info.config":
                continue
            z.writestr(info.filename, new_model if info.filename == MODEL else data)
    unmatched = sorted(set(wanted) - {n for n, _, _ in objects(model)})
    for name in unmatched:
        print(f"   no plate object named {name}; rename it or pass --map OBJECT=SOURCE")
    print(f"-> {out} ({touched} objects changed)")


def main(argv):
    if not argv or argv[0] in ("-h", "--help") or argv[0] not in ("show", "apply"):
        print(__doc__.strip())
        return
    if argv[0] == "show":
        show(argv[1:])
        return
    args = argv[1:]
    include_machine = "--all" in args
    mapping, rest, i = {}, [], 0
    while i < len(args):
        if args[i] == "--map":
            k, v = args[i + 1].split("=", 1)
            mapping[k] = v
            i += 2
            continue
        if args[i] != "--all":
            rest.append(args[i])
        i += 1
    if len(rest) < 2:
        sys.exit("apply needs <plate.3mf> <out.3mf> <source.3mf> [...]")
    apply(rest[0], rest[1], rest[2:], include_machine, mapping)


if __name__ == "__main__":
    main(sys.argv[1:])
