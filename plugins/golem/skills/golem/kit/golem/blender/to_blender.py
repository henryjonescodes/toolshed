"""Build an editable Blender file from Bambu Studio 3MFs and CAD meshes.

  Blender --background --factory-startup --python to_blender.py -- <out.blend> <input> [<input> ...]
      [--template <studio.3mf>] [--no-bed]

An input is a 3MF (a Studio project keeps its plates, objects, parts, filaments and settings)
or an STL with optional placement: part.stl::plate=2,x=60,y=60,filament=4,name=bin
A sidecar <stem>.cad.json next to an STL adds its generator record, for example
{"source": "tools/make_bins.py", "args": ["bin_1x2"], "params": {"L": 1, "W": 2},
 "filament": 4, "plate": 1, "x": 128, "y": 128}; spec keys win over sidecar keys.

What the file holds:
  - units in millimetres, one Blender unit per mm
  - a collection per plate ("Plate 1" ...), and "Outside" for objects on no plate
  - an empty per Studio object at its plate position, with one mesh child per part
  - one material per filament slot, named "F<slot> <type> <colour>", colored from the project
  - custom properties (prefix bambu_) on the scene, objects, parts and materials carrying
    every Studio setting and generator record, read back by from_blender.py
  - a "Bambu bed" reference collection: each plate's bed outline and build volume, never exported
Plates sit where Studio puts them, one bed width and a fifth apart, so Blender world positions
match Studio's.
"""
import json
import math
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import studio3mf as s3  # noqa: E402

REF = "Bambu bed"


def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_rgba(h):
    h = (h or "#808080").lstrip("#")[:6]
    return tuple(srgb_to_linear(int(h[i:i + 2], 16) / 255) for i in (0, 2, 4)) + (1.0,)


def material(slot, fil):
    name = f"F{slot} {fil.get('type', '')} {fil.get('colour', '')}".strip()
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    rgba = hex_rgba(fil.get("colour"))
    mat.diffuse_color = rgba
    try:
        if not mat.node_tree:
            mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if bsdf:
            bsdf.inputs["Base Color"].default_value = rgba
            bsdf.inputs["Roughness"].default_value = 0.55
    except (AttributeError, TypeError):
        pass
    mat["bambu_filament"] = slot
    mat.use_fake_user = True   # kept in the file even before any part uses it, so every slot can be assigned
    mat["bambu_filament_info"] = json.dumps(fil)
    return mat


def collection(name, parent=None):
    col = bpy.data.collections.get(name)
    if not col:
        col = bpy.data.collections.new(name)
        (parent or bpy.context.scene.collection).children.link(col)
    return col


def to_matrix(t):
    from mathutils import Matrix
    return Matrix(t)


def mesh_object(name, verts, tris, mat, col):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], tris)
    me.update()
    if mat:
        me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    col.objects.link(ob)
    return ob


def bed_reference(n_plates, bed, height, cols):
    ref = collection(REF)
    ref["bambu_reference"] = True
    for p in range(1, n_plates + 1):
        ox, oy = s3.plate_origin(p, n_plates, bed, cols)
        v = [(ox + x, oy + y, z) for z in (0.0, height) for x, y in ((0, 0), (bed[0], 0), (bed[0], bed[1]), (0, bed[1]))]
        f = [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        vol = mesh_object(f"Plate {p} build volume", v, f, None, ref)
        vol.display_type = "WIRE"
        vol.hide_select = True
        plate = mesh_object(f"Plate {p} bed", v[:4], [(0, 1, 2, 3)], None, ref)
        plate.color = (0.25, 0.25, 0.27, 1)
        plate.hide_select = True
        cu = bpy.data.curves.new(f"Plate {p} label", "FONT")
        cu.body, cu.size = f"Plate {p}", 12
        label = bpy.data.objects.new(f"Plate {p} label", cu)
        label.location = (ox + 4, oy - 16, 0)
        label.hide_select = True
        ref.objects.link(label)
    for ob in ref.objects:
        ob["bambu_export"] = False
        ob.hide_render = True


def add_project(proj, path, filament_mats, scene_plates):
    for obj in proj.objects:
        col = collection(f"Plate {obj.plate}") if obj.plate else collection("Outside")
        root = bpy.data.objects.new(obj.name, None)
        root.empty_display_type, root.empty_display_size = "PLAIN_AXES", 5
        col.objects.link(root)
        root.matrix_world = to_matrix(obj.transform)
        root["bambu_object_id"] = obj.id
        root["bambu_filament"] = obj.filament
        root["bambu_meta"] = json.dumps(obj.meta)
        root["bambu_source"] = os.path.abspath(path)
        for k, part in enumerate(obj.parts):
            ob = mesh_object(part.name, part.verts, part.tris, filament_mats.get(part.filament), col)
            ob.parent = root
            ob.matrix_parent_inverse.identity()
            ob.matrix_basis = to_matrix(part.matrix)
            ob["bambu_part_name"] = part.name
            ob["bambu_part_index"] = k
            ob["bambu_filament"] = part.filament
            ob["bambu_subtype"] = part.subtype
            ob["bambu_meta"] = json.dumps(part.meta)
            if part.subtype != "normal_part":
                ob.display_type = "WIRE"
            if part.paint:
                table = sorted(set(part.paint))
                attr = ob.data.attributes.new("bambu_paint", "INT", "FACE")
                attr.data.foreach_set("value", [table.index(c) for c in part.paint])
                ob["bambu_paint_table"] = table
    for p in proj.plates:
        scene_plates.setdefault(p["id"], p)


def add_stl(spec, filament_mats, n_plates, bed, cols):
    path, _, opts = spec.partition("::")
    info = {}
    side = os.path.splitext(path)[0] + ".cad.json"
    if os.path.exists(side):
        info.update(json.load(open(side)))
    for kv in filter(None, opts.split(",")):
        k, v = kv.split("=", 1)
        info[k] = v
    plate = int(info.get("plate", 1))
    verts, tris = s3.read_stl(path)
    xs, ys, zs = [v[0] for v in verts], [v[1] for v in verts], [v[2] for v in verts]
    cx, cy, z0 = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, min(zs)
    verts = [(x - cx, y - cy, z - z0) for x, y, z in verts]
    ox, oy = s3.plate_origin(plate, n_plates, bed, cols)
    name = info.get("name") or os.path.splitext(os.path.basename(path))[0]
    filament = int(info.get("filament", 1))
    col = collection(f"Plate {plate}")
    root = bpy.data.objects.new(name, None)
    root.empty_display_type, root.empty_display_size = "PLAIN_AXES", 5
    col.objects.link(root)
    root.location = (ox + float(info.get("x", bed[0] / 2)), oy + float(info.get("y", bed[1] / 2)), 0)
    root["bambu_filament"] = filament
    root["bambu_meta"] = "{}"
    root["bambu_source"] = os.path.abspath(path)
    cad = {k: v for k, v in info.items() if k not in ("plate", "x", "y")}
    if os.path.exists(side):
        root["bambu_cad"] = json.dumps(cad)
        # Each generator param becomes its own custom property, so it can be edited in the N panel
        for k, v in (cad.get("params") or {}).items():
            root["cad_" + k] = v if isinstance(v, (int, float, str)) else json.dumps(v)
    ob = mesh_object(name + " body", verts, tris, filament_mats.get(filament), col)
    ob.parent = root
    ob["bambu_part_name"] = name
    ob["bambu_filament"] = filament
    ob["bambu_subtype"] = "normal_part"
    return plate


def setup_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    sc = bpy.context.scene
    us = sc.unit_settings
    us.system, us.scale_length, us.length_unit = "METRIC", 0.001, "MILLIMETERS"
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == "VIEW_3D":
                    space.clip_start, space.clip_end = 0.1, 20000
                    space.shading.color_type = "MATERIAL"
                    space.overlay.grid_scale = 1.0
    return sc


def main(argv):
    out, rest = argv[0], argv[1:]
    template, bed_ref = None, "--no-bed" not in rest
    rest = [a for a in rest if a != "--no-bed"]
    if "--template" in rest:
        i = rest.index("--template"); template = rest[i + 1]; del rest[i:i + 2]
    projects = [(p, s3.read(p)) for p in rest if p.lower().endswith(".3mf")]
    stls = [p for p in rest if p.split("::")[0].lower().endswith(".stl")]
    unknown = [p for p in rest if p not in stls and not p.lower().endswith(".3mf")]
    if unknown:
        sys.exit(f"unsupported inputs: {unknown}")
    base = s3.read(template) if template else next((pr for _, pr in projects if pr.settings), None)
    sc = setup_scene()
    bed = base.bed if base else (256.0, 256.0)
    height = base.height if base else 256.0
    fils = list(base.filaments) if base else []
    stl_plates = [int((dict(kv.split("=", 1) for kv in filter(None, p.partition("::")[2].split(","))).get("plate", 1))) for p in stls]
    n_plates = max([1] + [pl["id"] for _, pr in projects for pl in pr.plates] + stl_plates)
    cols = math.ceil(math.sqrt(n_plates))
    used = {pt.filament for _, pr in projects for o in pr.objects for pt in o.parts} | {1}
    for spec in stls:
        info = dict(kv.split("=", 1) for kv in filter(None, spec.partition("::")[2].split(",")))
        used.add(int(info.get("filament", 1)))
    while len(fils) < max(used):
        fils.append({"colour": "#9A9A9A", "type": "PLA", "settings_id": ""})
    mats = {i: material(i, f) for i, f in enumerate(fils, start=1)}
    plates = {}
    for path, proj in projects:
        if proj.plates and math.ceil(math.sqrt(max(pl["id"] for pl in proj.plates))) != cols:
            for obj in proj.objects:   # move each object from its file's plate grid to this file's
                if obj.plate:
                    n_src = max(pl["id"] for pl in proj.plates)
                    sx, sy = s3.plate_origin(obj.plate, n_src, proj.bed)
                    dx, dy = s3.plate_origin(obj.plate, n_plates, bed, cols)
                    obj.transform = s3.matmul(s3.translation(dx - sx, dy - sy), obj.transform)
        add_project(proj, path, mats, plates)
    for spec in stls:
        add_stl(spec, mats, n_plates, bed, cols)
    if bed_ref:
        bed_reference(n_plates, bed, height, cols)
    sc["bambu_template"] = os.path.abspath(template or (base.template if base else ""))
    sc["bambu_bed"] = list(bed)
    sc["bambu_height"] = height
    sc["bambu_printer"] = base.printer if base else ""
    sc["bambu_plate_cols"] = cols
    sc["bambu_plates"] = json.dumps({str(k): v for k, v in sorted(plates.items())})
    sc["bambu_filaments"] = json.dumps(fils)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))
    n_obj = sum(1 for o in bpy.data.objects if o.type == "EMPTY" and "bambu_filament" in o)
    n_part = sum(1 for o in bpy.data.objects if "bambu_part_name" in o)
    print(f"to_blender: {n_obj} objects, {n_part} parts, {n_plates} plates, {len(mats)} filaments -> {out}")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:])
