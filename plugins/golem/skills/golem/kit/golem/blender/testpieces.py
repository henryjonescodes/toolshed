"""Add quick test pieces to a bridge .blend: a height band cut from a multicolor object, or a font tile.

  Blender --background <in.blend> --python testpieces.py -- band <out.blend> --object NAME
      --box x0,y0,x1,y1 --z z0:z1 [--plate N] [--at x,y]
  Blender --background <in.blend> --python testpieces.py -- fonttile <out.blend>
      --text "Mky J-C çae" [--fonts a.ttf,b.ttf] [--sizes 3.2,4,5] [--base F] [--ink F]
      [--depth 0.4] [--thick 1.2] [--plate N] [--at x,y]

band: intersects every part of the named object (a top-level object from to_blender) with a
box, in that object's own coordinates, keeps only z0..z1 and sets it on the bed as a new
object. The same layers print in minutes instead of hours, with every color in them.
fonttile: a flat tile in the base filament with the text inlaid flush into its underside in
the ink filament, mirrored so it reads with the tile turned over: rows run through every font
in every size, top to bottom. It tests what a printed inlay of that text will look like.
Both are added to the plate's collection and exported by from_blender.py like anything else.
"""
import os
import sys

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import studio3mf as s3  # noqa: E402

SUP = "/System/Library/Fonts/Supplemental/"


def arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv else default


def material_for(slot):
    for m in bpy.data.materials:
        if m.get("bambu_filament") == slot:
            return m
    return None


def plate_spot(plate, at):
    sc = bpy.context.scene
    bed = tuple(sc.get("bambu_bed", (256, 256)))
    n = max([1] + [int(c.name.split()[1]) for c in bpy.data.collections if c.name.startswith("Plate ") and c.name.split()[1].isdigit()])
    ox, oy = s3.plate_origin(plate, n, bed, int(sc.get("bambu_plate_cols", 0)) or None)
    x, y = at if at else (bed[0] / 2, bed[1] / 2)
    col = bpy.data.collections.get(f"Plate {plate}") or bpy.data.collections.new(f"Plate {plate}")
    if col.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(col)
    return Vector((ox + x, oy + y, 0)), col


def new_root(name, col, loc):
    root = bpy.data.objects.new(name, None)
    root.empty_display_type, root.empty_display_size = "PLAIN_AXES", 5
    col.objects.link(root)
    root.location = loc
    root["bambu_meta"] = "{}"
    return root


def boolean(target, cutter, op):
    mod = target.modifiers.new(op.lower(), "BOOLEAN")
    mod.operation, mod.solver, mod.object = op, "EXACT", cutter
    mod.use_self, mod.use_hole_tolerant = True, True
    bpy.context.view_layer.objects.active = target
    bpy.ops.object.modifier_apply(modifier=mod.name)


def box_mesh(name, x0, y0, x1, y1, z0, z1):
    v = [(x, y, z) for z in (z0, z1) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    me = bpy.data.meshes.new(name)
    me.from_pydata(v, [], f)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def band(argv):
    src = bpy.data.objects[arg(argv, "--object")]
    x0, y0, x1, y1 = map(float, arg(argv, "--box").split(","))
    z0, z1 = map(float, arg(argv, "--z").split(":"))
    plate = int(arg(argv, "--plate", 1))
    at = tuple(map(float, arg(argv, "--at").split(","))) if arg(argv, "--at") else None
    loc, col = plate_spot(plate, at)
    root = new_root(f"{src.name} band z{z0:g}-{z1:g}", col, loc)
    root["bambu_filament"] = src.get("bambu_filament", 1)
    cutter = box_mesh("band cutter", x0, y0, x1, y1, z0, z1)
    cutter.matrix_world = src.matrix_world.copy()   # the box is in the object's own coordinates
    center = Matrix.Translation((-(x0 + x1) / 2, -(y0 + y1) / 2, -z0))
    kept = 0
    for child in sorted(src.children, key=lambda c: c.get("bambu_part_index", 10 ** 6)):
        if child.type != "MESH":
            continue
        ob = child.copy()
        ob.data = child.data.copy()
        col.objects.link(ob)
        ob.parent = None
        ob.matrix_world = child.matrix_world.copy()
        boolean(ob, cutter, "INTERSECT")
        if not ob.data.polygons:
            bpy.data.objects.remove(ob)
            continue
        ob.data.transform(src.matrix_world.inverted() @ ob.matrix_world)
        ob.data.transform(center)
        ob.matrix_world = Matrix.Identity(4)
        ob.parent = root
        ob.matrix_parent_inverse.identity()
        kept += 1
    bpy.data.objects.remove(cutter)
    print(f"band: {kept} parts, {x1 - x0:g} x {y1 - y0:g} x {z1 - z0:g} mm on plate {plate}")


def fonttile(argv):
    text = arg(argv, "--text", "Mky J-C çae")
    fonts = arg(argv, "--fonts", ",".join(SUP + f for f in ("Arial Rounded Bold.ttf", "Verdana Bold.ttf", "DIN Alternate Bold.ttf"))).split(",")
    sizes = [float(s) for s in arg(argv, "--sizes", "3.2,4,5").split(",")]
    base, ink = int(arg(argv, "--base", 4)), int(arg(argv, "--ink", 5))
    depth, thick = float(arg(argv, "--depth", 0.4)), float(arg(argv, "--thick", 1.2))
    plate = int(arg(argv, "--plate", 1))
    at = tuple(map(float, arg(argv, "--at").split(","))) if arg(argv, "--at") else None
    row_gap, font_gap, margin = 1.8, 3.5, 2.5
    rows = [(f, s) for f in fonts for s in sizes]
    glyphs = []
    for path, size in rows:
        cu = bpy.data.curves.new("txt", "FONT")
        cu.body, cu.font, cu.size = text, bpy.data.fonts.load(path), size
        cu.align_x, cu.align_y, cu.extrude = "CENTER", "CENTER", depth / 2
        ob = bpy.data.objects.new("txt", cu)
        bpy.context.scene.collection.objects.link(ob)
        glyphs.append((ob, path, size))
    bpy.context.view_layer.update()
    width = max(g.dimensions.x for g, _, _ in glyphs) + 2 * margin
    height = sum(s for _, s in rows) + row_gap * (len(rows) - 1) + (font_gap - row_gap) * (len(fonts) - 1) + 2 * margin
    loc, col = plate_spot(plate, at)
    root = new_root(f"font tile {text}", col, loc)
    root["bambu_filament"] = base
    ink_parts = []
    y, last = height / 2 - margin, None
    for ob, path, size in glyphs:
        if last and last != path:
            y -= font_gap - row_gap
        last = path
        y -= size / 2
        ob.location = (0, y, depth / 2)
        ob.scale.x = -1   # mirrored: reads right way round from below
        bpy.context.view_layer.update()
        me = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        me.transform(ob.matrix_world)
        if ob.scale.x < 0:
            me.flip_normals()
        bpy.data.objects.remove(ob)
        ink_parts.append(me)
        y -= size / 2 + row_gap
    ink_me = bpy.data.meshes.new("ink")
    import bmesh
    bm = bmesh.new()
    for me in ink_parts:
        bm.from_mesh(me)
    bm.to_mesh(ink_me)
    bm.free()
    slab = box_mesh("tile", -width / 2, -height / 2, width / 2, height / 2, 0, thick)
    cutter = bpy.data.objects.new("ink cutter", ink_me.copy())
    bpy.context.scene.collection.objects.link(cutter)
    for v in cutter.data.vertices:
        if v.co.z < depth / 2:
            v.co.z -= 1.0
    boolean(slab, cutter, "DIFFERENCE")
    bpy.data.objects.remove(cutter)
    inlay = bpy.data.objects.new("ink", ink_me)
    for k, (ob, slot, name) in enumerate(((slab, base, "tile"), (inlay, ink, "ink"))):
        for c in ob.users_collection:
            c.objects.unlink(ob)
        col.objects.link(ob)
        ob.parent = root
        ob.location = (0, 0, 0)
        ob["bambu_part_name"], ob["bambu_filament"], ob["bambu_subtype"] = name, slot, "normal_part"
        ob["bambu_part_index"] = k
        mat = material_for(slot)
        if mat:
            ob.data.materials.clear()
            ob.data.materials.append(mat)
    print(f"fonttile: {width:.1f} x {height:.1f} mm, {len(rows)} rows ({len(fonts)} fonts x {len(sizes)} sizes) on plate {plate}")


def main(argv):
    kind, out = argv[0], argv[1]
    {"band": band, "fonttile": fonttile}[kind](argv[2:])
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))
    print(f"-> {out}")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:])
