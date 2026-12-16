"""Export a Blender scene to a Bambu Studio project, and optionally STLs, without dropping anything.

  Blender --background <file.blend> --python from_blender.py -- <out.3mf>
      [--template <studio.3mf>] [--stl-dir <dir>] [--default-filament N] [--skip-hidden] [--report <report.json>]

Also runs from Blender's Text Editor (Run Script) with no arguments: it writes
<blend name>_bambu.3mf next to the .blend and prints the report to the system console.

How the scene maps to Studio:
  - Each top-level object is a Studio object; every mesh, curve or text below it is a part.
    A lone mesh is a one-part object. Modifiers are applied; the source objects are untouched.
  - Plate: the "Plate N" collection the top object is in, else its bambu_plate property, else
    the plate its position falls on. Objects in "Outside" or off every bed stay in the project
    but on no plate, as Studio's own "Outside" list.
  - Filament slot, first that is set: the part's bambu_filament, its first material's
    bambu_filament, a material named "F<n> ...", the top object's bambu_filament, --default-filament.
  - Print settings come from --template, else the scene's bambu_template (the 3MF it was built from).
  - With --stl-dir, an object that came from a part manifest gets its <name>.cad.json back,
    with params edited in Blender and a note of the modifiers applied on top.
  - Collections marked bambu_reference ("Bambu bed") and objects with bambu_export = False are left out.
Every object in the file is listed in the report as exported or skipped with its reason, and
the export stops before writing if any part has no filament.
"""
import json
import math
import os
import re
import sys

import bpy

if "__file__" in globals():
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    import studio3mf as s3
except ImportError:  # run from the Text Editor: the module sits beside this script on disk
    text = bpy.context.space_data.text if bpy.context.space_data and hasattr(bpy.context.space_data, "text") else None
    if text and text.filepath:
        sys.path.insert(0, os.path.dirname(os.path.dirname(bpy.path.abspath(text.filepath))))
    import studio3mf as s3

GEOMETRY = {"MESH", "CURVE", "SURFACE", "META", "FONT"}


def is_reference(ob):
    if ob.get("bambu_export") is False or ob.get("bambu_export") == 0:
        return "bambu_export is off"
    for col in ob.users_collection:
        if col.get("bambu_reference") or col.name == "Bambu bed":
            return f"in reference collection {col.name}"
    return None


def root_of(ob):
    while ob.parent and not is_reference(ob.parent):
        ob = ob.parent
    return ob


def filament_of(ob, root, default):
    if "bambu_filament" in ob:
        return int(ob["bambu_filament"]), "part property"
    for slot in getattr(ob, "material_slots", []):
        mat = slot.material
        if mat is None:
            continue
        if "bambu_filament" in mat:
            return int(mat["bambu_filament"]), f"material {mat.name}"
        m = re.match(r"F(\d+)\b", mat.name)
        if m:
            return int(m.group(1)), f"material {mat.name}"
    if "bambu_filament" in root:
        return int(root["bambu_filament"]), f"object {root.name}"
    if default:
        return int(default), "--default-filament"
    return None, "no filament set"


def plate_of(root, n_plates, bed, cols):
    for col in root.users_collection:
        m = re.match(r"Plate (\d+)$", col.name)
        if m:
            return int(m.group(1)), col.name
        if col.name == "Outside":
            return None, "Outside"
    if "bambu_plate" in root:
        return int(root["bambu_plate"]), "bambu_plate"
    loc = root.matrix_world.translation
    p = s3.plate_of(loc.x, loc.y, n_plates, bed, cols)
    return p, "position" if p else "off every bed"


def cad_record(root):
    """The part manifest the object came in with, updated with any cad_ params edited in Blender."""
    if "bambu_cad" not in root:
        return None
    m = json.loads(root["bambu_cad"])
    for k in list((m.get("params") or {})):
        if "cad_" + k in root:
            m["params"][k] = root["cad_" + k]
    mods = [ob for ob in root.children_recursive if getattr(ob, "modifiers", None) and len(ob.modifiers)]
    m["blender"] = {"blend": bpy.data.filepath, "object": root.name,
                    "modifiers": {ob.name: [md.type for md in ob.modifiers] for ob in mods}}
    return m


def triangles(ob, depsgraph):
    ev = ob.evaluated_get(depsgraph)
    me = ev.to_mesh()
    try:
        me.calc_loop_triangles()
        mw = ob.matrix_world
        verts = [tuple(mw @ v.co) for v in me.vertices]
        tris = [tuple(t.vertices) for t in me.loop_triangles]
        paint = None
        table = ob.get("bambu_paint_table")
        if table and "bambu_paint" in me.attributes:
            idx = [0] * len(me.polygons)
            me.attributes["bambu_paint"].data.foreach_get("value", idx)
            paint = [list(table)[idx[t.polygon_index]] for t in me.loop_triangles]
        return verts, tris, paint
    finally:
        ev.to_mesh_clear()


def main(argv):
    blend = bpy.data.filepath
    out = argv[0] if argv and not argv[0].startswith("--") else os.path.splitext(blend)[0] + "_bambu.3mf"
    opts = {}
    for flag in ("--template", "--stl-dir", "--default-filament", "--report"):
        if flag in argv:
            opts[flag] = argv[argv.index(flag) + 1]
    skip_hidden = "--skip-hidden" in argv
    sc = bpy.context.scene
    template = opts.get("--template") or sc.get("bambu_template")
    if not template or not os.path.exists(template):
        sys.exit(f"no Studio template: pass --template <studio.3mf> (scene has {template!r})")
    base = s3.read(template) if template.lower().endswith(".3mf") else None
    bed = tuple(sc.get("bambu_bed", base.bed if base else (256, 256)))
    blender_cols = int(sc.get("bambu_plate_cols", 0)) or None
    depsgraph = bpy.context.evaluated_depsgraph_get()
    in_layer = set(bpy.context.view_layer.objects)
    report, groups = [], {}
    n_guess = max([1] + [int(m.group(1)) for c in bpy.data.collections for m in [re.match(r"Plate (\d+)$", c.name)] if m])
    for ob in bpy.data.objects:
        reason = is_reference(ob)
        if ob.type == "EMPTY" or reason and ob.type not in GEOMETRY:
            continue
        if ob.type not in GEOMETRY:
            report.append({"object": ob.name, "status": "skipped", "reason": f"type {ob.type} has no geometry"})
            continue
        if reason:
            report.append({"object": ob.name, "status": "skipped", "reason": reason})
            continue
        if ob not in in_layer:
            report.append({"object": ob.name, "status": "skipped", "reason": "not in the view layer (collection excluded or unlinked)"})
            continue
        hidden = ob.hide_get() or ob.hide_viewport
        if hidden and skip_hidden:
            report.append({"object": ob.name, "status": "skipped", "reason": "hidden, --skip-hidden"})
            continue
        groups.setdefault(root_of(ob), []).append((ob, hidden))
    n_plates = max([n_guess] + [int(r["bambu_plate"]) for r in groups if "bambu_plate" in r])
    proj = s3.Project()
    proj.template = template
    plates_meta = json.loads(sc.get("bambu_plates", "{}"))
    proj.plates = [{"id": int(k), "name": v.get("name", ""), "meta": v.get("meta", {})} for k, v in plates_meta.items()]
    missing = []
    order = sorted(groups, key=lambda r: (r.get("bambu_object_id", 10 ** 9), r.name))
    cad_of = {}
    for root in order:
        plate, why = plate_of(root, n_plates, bed, blender_cols)
        meta = json.loads(root.get("bambu_meta", "{}"))
        obj = s3.Obj(int(root.get("bambu_object_id", 0)), root.get("bambu_object_name", root.name), meta,
                     plate=plate, filament=int(root.get("bambu_filament", 1)))
        cad_of[id(obj)] = cad_record(root)
        if plate:   # move from Blender's plate grid to Studio's for the plate count written
            bx, by = s3.plate_origin(plate, n_plates, bed, blender_cols)
            sx, sy = s3.plate_origin(plate, n_plates, bed)
            shift = (sx - bx, sy - by)
        else:
            shift = (0.0, 0.0)
        # Studio gives overlapping volume to the later part, so keep the imported order; new parts go last
        for ob, hidden in sorted(groups[root], key=lambda e: (e[0].get("bambu_part_index", 10 ** 6), e[0].name)):
            fil, fil_why = filament_of(ob, root, opts.get("--default-filament"))
            verts, tris, paint = triangles(ob, depsgraph)
            if not tris:
                report.append({"object": ob.name, "status": "skipped", "reason": "no faces after modifiers"})
                continue
            if fil is None:
                missing.append(ob.name)
            verts = [(x + shift[0], y + shift[1], z) for x, y, z in verts]
            name = ob.get("bambu_part_name", ob.name)
            pmeta = json.loads(ob.get("bambu_meta", "{}"))
            obj.parts.append(s3.Part(0, name, fil or 0, ob.get("bambu_subtype", "normal_part"), pmeta, None, verts, tris, paint))
            report.append({"object": ob.name, "status": "exported", "studio_object": obj.name, "part": name,
                           "filament": fil, "filament_from": fil_why, "plate": plate, "plate_from": why,
                           "triangles": len(tris), "hidden": hidden})
        if obj.parts:
            proj.objects.append(obj)
    for r in report:
        flag = "  (hidden)" if r.get("hidden") else ""
        if r["status"] == "exported":
            print(f"  ok   {r['object']}: {r['studio_object']}/{r['part']}, F{r['filament']} ({r['filament_from']}), "
                  f"plate {r['plate']} ({r['plate_from']}), {r['triangles']} tris{flag}")
        else:
            print(f"  skip {r['object']}: {r['reason']}")
    if "--report" in opts:
        json.dump(report, open(opts["--report"], "w"), indent=1)
    if missing:
        sys.exit(f"no filament for {missing}: set bambu_filament, use an F<n> material, or pass --default-filament")
    if not os.path.isfile(template or ""):
        sys.exit("no Studio project to take print settings from. Re-run  with "
                 "--template <any 3MF saved by Bambu Studio for your printer>")
    n = s3.write(os.path.abspath(out), proj, template)
    print(f"from_blender: {len(proj.objects)} objects, {n} parts, {sum(1 for r in report if r['status'] == 'skipped')} skipped -> {out}")
    if "--stl-dir" in opts:
        os.makedirs(opts["--stl-dir"], exist_ok=True)
        for obj in proj.objects:
            verts, tris = [], []
            for part in obj.parts:
                if part.subtype != "normal_part":
                    continue
                base_i = len(verts)
                verts += part.verts
                tris += [(a + base_i, b + base_i, c + base_i) for a, b, c in part.tris]
            cx = (min(v[0] for v in verts) + max(v[0] for v in verts)) / 2
            cy = (min(v[1] for v in verts) + max(v[1] for v in verts)) / 2
            z0 = min(v[2] for v in verts)
            safe = re.sub(r"[^\w.-]+", "_", obj.name)
            s3.write_stl(os.path.join(opts["--stl-dir"], safe + ".stl"), [(x - cx, y - cy, z - z0) for x, y, z in verts], tris, obj.name)
            if cad_of.get(id(obj)):
                with open(os.path.join(opts["--stl-dir"], safe + ".cad.json"), "w") as f:
                    json.dump(cad_of[id(obj)], f, indent=2)
        print(f"  STLs -> {opts['--stl-dir']}")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
