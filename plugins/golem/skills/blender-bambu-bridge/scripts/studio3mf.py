"""Read and write Bambu Studio 3MF projects with the standard library only.

Runs under plain python3 and inside Blender's Python. A project reads as:

  Project(filaments, bed, height, printer, settings, plates, objects, template)
    objects: [Obj(id, name, meta, transform, plate, parts)]
      parts: [Part(id, name, filament, subtype, meta, matrix, verts, tris, paint)]

Transforms are 4x4 row lists in column-vector form (translation in the last column).
Every zip entry is read once, up front: a second pass over a ZipFile opened on a
large project can fail with "Bad magic number".
"""
import json
import math
import re
import uuid
import zipfile

PLATE_STRIDE = 1.2   # Studio spaces plates one bed width and a fifth apart
IDENTITY = [[1.0, 0, 0, 0], [0, 1.0, 0, 0], [0, 0, 1.0, 0], [0, 0, 0, 1.0]]
OWN_KEYS = {"name", "extruder", "matrix", "source_file", "source_object_id", "source_volume_id",
            "source_offset_x", "source_offset_y", "source_offset_z", "face_count"}


class Part:
    def __init__(self, id, name, filament, subtype="normal_part", meta=None, matrix=None, verts=None, tris=None, paint=None):
        self.id, self.name, self.filament, self.subtype = id, name, filament, subtype
        self.meta = meta or {}
        self.matrix = matrix or [r[:] for r in IDENTITY]
        self.verts, self.tris, self.paint = verts or [], tris or [], paint


class Obj:
    def __init__(self, id, name, meta=None, transform=None, plate=None, parts=None, filament=1):
        self.id, self.name, self.meta = id, name, meta or {}
        self.transform = transform or [r[:] for r in IDENTITY]
        self.plate, self.parts, self.filament = plate, parts or [], filament


class Project:
    def __init__(self):
        self.filaments = []      # [{"colour": "#RRGGBB", "type": "PLA", "settings_id": ...}], slot n is index n-1
        self.bed = (256.0, 256.0)
        self.height = 256.0
        self.printer = ""
        self.settings = None     # project_settings.config as a dict, or None
        self.plates = []         # [{"id": 1, "name": "", "meta": {...}}]
        self.objects = []
        self.template = None     # path the settings came from


def parse_transform(s):
    """3MF 'm00 m01 m02 m10 m11 m12 m20 m21 m22 m30 m31 m32' (row vectors) to a column-vector 4x4."""
    m = [float(x) for x in s.split()]
    return [[m[0], m[3], m[6], m[9]], [m[1], m[4], m[7], m[10]], [m[2], m[5], m[8], m[11]], [0, 0, 0, 1.0]]


def format_transform(t):
    return " ".join(f"{v:.6g}" for v in (t[0][0], t[1][0], t[2][0], t[0][1], t[1][1], t[2][1],
                                          t[0][2], t[1][2], t[2][2], t[0][3], t[1][3], t[2][3]))


def matmul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def apply(t, verts):
    return [(t[0][0] * x + t[0][1] * y + t[0][2] * z + t[0][3],
             t[1][0] * x + t[1][1] * y + t[1][2] * z + t[1][3],
             t[2][0] * x + t[2][1] * y + t[2][2] * z + t[2][3]) for x, y, z in verts]


def translation(x, y, z=0.0):
    t = [r[:] for r in IDENTITY]
    t[0][3], t[1][3], t[2][3] = x, y, z
    return t


def plate_origin(plate, n_plates, bed, cols=None):
    """World XY of a plate's bed corner in Studio's plate grid."""
    cols = cols or math.ceil(math.sqrt(max(n_plates, 1)))
    col, row = (plate - 1) % cols, (plate - 1) // cols
    return col * bed[0] * PLATE_STRIDE, -row * bed[1] * PLATE_STRIDE


def plate_of(x, y, n_plates, bed, cols=None):
    """The plate whose bed holds the point, or None."""
    for p in range(1, n_plates + 1):
        ox, oy = plate_origin(p, n_plates, bed, cols)
        if ox <= x <= ox + bed[0] and oy <= y <= oy + bed[1]:
            return p
    return None


_MESH = re.compile(r'<object\s+id="(\d+)"[^>]*?(?:name="([^"]*)")?[^>]*>\s*<mesh>(.*?)</mesh>', re.S)
_COMPS = re.compile(r'<object\s+id="(\d+)"[^>]*?(?:name="([^"]*)")?[^>]*>\s*<components>(.*?)</components>', re.S)
_COMP = re.compile(r'<component\s+([^>]*?)/?>')
_VERT = re.compile(r'<vertex\s+x="([-\d.eE+]+)"\s+y="([-\d.eE+]+)"\s+z="([-\d.eE+]+)"')
_TRI = re.compile(r'<triangle\s+v1="(\d+)"\s+v2="(\d+)"\s+v3="(\d+)"([^>]*)/>')
_ATTR = re.compile(r'([\w:]+)="([^"]*)"')
_ITEM = re.compile(r'<item\s+([^>]*?)/?>')
_META = re.compile(r'<metadata\s+key="([^"]*)"\s+value="([^"]*)"\s*/>')


def _meshes(text, path):
    out = {}
    for oid, name, body in _MESH.findall(text):
        verts = [(float(a), float(b), float(c)) for a, b, c in _VERT.findall(body)]
        tris, paint = [], []
        for a, b, c, rest in _TRI.findall(body):
            tris.append((int(a), int(b), int(c)))
            m = re.search(r'paint_color="([^"]*)"', rest)
            paint.append(m.group(1) if m else "")
        out[(path, oid)] = (name, verts, tris, paint if any(paint) else None)
    return out


def _block_meta(block):
    return {k: v for k, v in _META.findall(re.sub(r"<part\b.*?</part>", "", block, flags=re.S))}


def read(path):
    """A Project from a Studio project, a Studio-exported 3MF, or a plain 3MF of meshes."""
    with zipfile.ZipFile(path) as z:
        files = {n: z.read(n) for n in z.namelist()}
    proj = Project()
    proj.template = path
    if "Metadata/project_settings.config" in files:
        s = json.loads(files["Metadata/project_settings.config"])
        proj.settings = s
        cols = s.get("filament_colour", [])
        for i, c in enumerate(cols):
            proj.filaments.append({"colour": c, "type": (s.get("filament_type") or [""] * len(cols))[i],
                                   "settings_id": (s.get("filament_settings_id") or [""] * len(cols))[i]})
        area = [tuple(map(float, c.split("x"))) for c in s.get("printable_area", ["0x0", "256x256"])]
        proj.bed = (max(a for a, _ in area), max(b for _, b in area))
        proj.height = float(s.get("printable_height", 256))
        proj.printer = s.get("printer_model", "")
    meshes = {}
    for name, data in files.items():
        if name.endswith(".model"):
            meshes.update(_meshes(data.decode(), "/" + name))
    root = files["3D/3dmodel.model"].decode()
    cfg = files.get("Metadata/model_settings.config", b"").decode()
    obj_cfg = {oid: block for oid, block in re.findall(r'<object\s+id="(\d+)"[^>]*>(.*?)</object>', cfg, re.S)}
    part_cfg = {}
    for block in obj_cfg.values():
        for attrs, body in re.findall(r'<part\s+([^>]*)>(.*?)</part>', block, re.S):
            a = dict(_ATTR.findall(attrs))
            part_cfg[a.get("id")] = (a.get("subtype", "normal_part"), dict(_META.findall(body)))
    plate_of_obj = {}
    for block in re.findall(r"<plate>(.*?)</plate>", cfg, re.S):
        meta = dict(_META.findall(re.sub(r"<model_instance>.*?</model_instance>", "", block, flags=re.S)))
        pid = int(meta.get("plater_id", len(proj.plates) + 1))
        proj.plates.append({"id": pid, "name": meta.get("plater_name", ""), "meta": meta})
        for inst in re.findall(r"<model_instance>(.*?)</model_instance>", block, re.S):
            plate_of_obj[dict(_META.findall(inst)).get("object_id")] = pid
    comps = {oid: (name, body) for oid, name, body in _COMPS.findall(root)}
    items = [dict(_ATTR.findall(a)) for a in _ITEM.findall(root.split("<build", 1)[1])] if "<build" in root else []
    for item in items:
        oid = item["objectid"]
        transform = parse_transform(item["transform"]) if "transform" in item else [r[:] for r in IDENTITY]
        meta = _block_meta(obj_cfg.get(oid, ""))
        name = meta.get("name") or (comps.get(oid) or meshes.get(("/3D/3dmodel.model", oid), ("object",)))[0] or f"object_{oid}"
        obj = Obj(int(oid), name, {k: v for k, v in meta.items() if k not in OWN_KEYS}, transform,
                  plate_of_obj.get(oid), filament=int(meta.get("extruder", 1)))
        if item.get("printable") == "0":
            obj.meta["printable"] = "0"
        refs = []
        if oid in comps:
            for c in _COMP.findall(comps[oid][1]):
                a = dict(_ATTR.findall(c))
                refs.append((a.get("p:path", "/3D/3dmodel.model"), a["objectid"],
                             parse_transform(a["transform"]) if "transform" in a else [r[:] for r in IDENTITY]))
        else:
            refs.append(("/3D/3dmodel.model", oid, [r[:] for r in IDENTITY]))
        for k, (mpath, mid, matrix) in enumerate(refs):
            mname, verts, tris, paint = meshes[(mpath, mid)]
            subtype, pmeta = part_cfg.get(mid, ("normal_part", {}))
            pname = pmeta.get("name") or mname or f"part_{k}"
            filament = int(pmeta.get("extruder", obj.filament))
            obj.parts.append(Part(int(mid), pname, filament, subtype,
                                  {k2: v for k2, v in pmeta.items() if k2 not in OWN_KEYS}, matrix, verts, tris, paint))
        proj.objects.append(obj)
    if not proj.plates and proj.objects:
        proj.plates = [{"id": 1, "name": "", "meta": {}}]
    return proj


def read_stl(path):
    """(verts, tris) from a binary or ASCII STL, with shared vertices merged."""
    import struct
    data = open(path, "rb").read()
    tri_pts = []
    if len(data) >= 84 and 84 + 50 * struct.unpack("<I", data[80:84])[0] == len(data):
        n = struct.unpack("<I", data[80:84])[0]
        for i in range(n):
            f = struct.unpack("<12f", data[84 + 50 * i: 84 + 50 * i + 48])
            tri_pts.append((f[3:6], f[6:9], f[9:12]))
    else:
        pts = [tuple(map(float, m)) for m in re.findall(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", data)]
        tri_pts = [tuple(pts[i:i + 3]) for i in range(0, len(pts) - 2, 3)]
    index, verts, tris = {}, [], []
    for tri in tri_pts:
        ids = []
        for p in tri:
            key = (round(p[0], 5), round(p[1], 5), round(p[2], 5))
            if key not in index:
                index[key] = len(verts)
                verts.append(tuple(p))
            ids.append(index[key])
        tris.append(tuple(ids))
    return verts, tris


def write_stl(path, verts, tris, name="part"):
    import struct
    with open(path, "wb") as f:
        f.write(name.encode()[:80].ljust(80, b" "))
        f.write(struct.pack("<I", len(tris)))
        for a, b, c in tris:
            p, q, r = verts[a], verts[b], verts[c]
            u = (q[0] - p[0], q[1] - p[1], q[2] - p[2])
            v = (r[0] - p[0], r[1] - p[1], r[2] - p[2])
            n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            ln = math.sqrt(sum(x * x for x in n)) or 1.0
            f.write(struct.pack("<12fH", n[0] / ln, n[1] / ln, n[2] / ln, *p, *q, *r, 0))


def _esc(s):
    return str(s).replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


def write(path, proj, template=None):
    """Write proj as a Studio project, taking print settings from template (a Studio-saved 3MF).

    Each object's parts are baked into object-local coordinates: origin at the parts' XY
    center and lowest Z, placed by the object's transform, which Studio drops to the bed.
    Returns the number of parts written."""
    template = template or proj.template
    with zipfile.ZipFile(template) as tz:
        tfiles = {n: tz.read(n) for n in tz.namelist()}
    settings = dict(proj.settings or json.loads(tfiles["Metadata/project_settings.config"]))
    tcfg = tfiles.get("Metadata/model_settings.config", b"").decode()
    default_maps = (re.search(r'<metadata key="filament_maps" value="([^"]*)"/>', tcfg) or [None, None])[1]
    n_fil = len(settings.get("filament_colour", [])) or 1
    plates = sorted({o.plate for o in proj.objects if o.plate} | {p["id"] for p in proj.plates}) or [1]
    n_plates = max(plates)
    meshes, objects, items, obj_cfg, assemble = [], [], [], [], []
    instances = {p: [] for p in range(1, n_plates + 1)}
    mesh_id, oid, n_parts = 0, 1000, 0
    for obj in proj.objects:
        world = [apply(matmul(obj.transform, p.matrix), p.verts) for p in obj.parts]
        pts = [v for w in world for v in w]
        if not pts:
            continue
        cx = (min(p[0] for p in pts) + max(p[0] for p in pts)) / 2
        cy = (min(p[1] for p in pts) + max(p[1] for p in pts)) / 2
        z0 = min(p[2] for p in pts)
        oid += 1
        comps, part_cfg = [], []
        for k, (part, wv) in enumerate(zip(obj.parts, world)):
            if not 1 <= part.filament <= n_fil:
                raise ValueError(f"{obj.name}/{part.name}: filament {part.filament} is not one of the template's {n_fil}")
            mesh_id += 1
            n_parts += 1
            vs = "".join(f'<vertex x="{x - cx:.5f}" y="{y - cy:.5f}" z="{z - z0:.5f}"/>' for x, y, z in wv)
            paint = part.paint or [""] * len(part.tris)
            ts = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"' + (f' paint_color="{pc}"' if pc else "") + "/>"
                         for (a, b, c), pc in zip(part.tris, paint))
            meshes.append(f'<object id="{mesh_id}" p:UUID="{uuid.uuid4()}" type="model"><mesh><vertices>{vs}</vertices>'
                          f'<triangles>{ts}</triangles></mesh></object>')
            comps.append(f'<component p:path="/3D/Objects/object_1.model" objectid="{mesh_id}" p:UUID="{uuid.uuid4()}" '
                         'transform="1 0 0 0 1 0 0 0 1 0 0 0"/>')
            extra = "".join(f'<metadata key="{_esc(k2)}" value="{_esc(v)}"/>' for k2, v in part.meta.items())
            part_cfg.append(f'<part id="{mesh_id}" subtype="{part.subtype}"><metadata key="name" value="{_esc(part.name)}"/>'
                            f'<metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>'
                            f'<metadata key="extruder" value="{part.filament}"/>{extra}</part>')
            assemble.append(f'<assemble_item object_id="{oid}" volume_id="{k}" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>')
        place = f"1 0 0 0 1 0 0 0 1 {cx:.4f} {cy:.4f} 0"
        printable = obj.meta.get("printable", "1")
        objects.append(f'<object id="{oid}" p:UUID="{uuid.uuid4()}" type="model"><components>{"".join(comps)}</components></object>')
        items.append(f'<item objectid="{oid}" p:UUID="{uuid.uuid4()}" transform="{place}" printable="{printable}"/>')
        extra = "".join(f'<metadata key="{_esc(k)}" value="{_esc(v)}"/>' for k, v in obj.meta.items() if k != "printable")
        # Studio prints a one-filament object with the object's extruder, whatever its parts say
        fils = {p.filament for p in obj.parts}
        obj_fil = fils.pop() if len(fils) == 1 else obj.filament
        obj_cfg.append(f'<object id="{oid}"><metadata key="name" value="{_esc(obj.name)}"/>'
                       f'<metadata key="extruder" value="{obj_fil}"/>{extra}{"".join(part_cfg)}</object>')
        if obj.plate:
            instances[obj.plate].append(f'<model_instance><metadata key="object_id" value="{oid}"/><metadata key="instance_id" value="0"/>'
                                        f'<metadata key="identify_id" value="{oid + 7000}"/></model_instance>')
        assemble.insert(0, f'<assemble_item object_id="{oid}" instance_id="0" transform="{place}" offset="0 0 0"/>')
    head = ('<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="en-US" '
            'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" '
            'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p">'
            '<metadata name="Application">BambuStudio-02.09.02.62</metadata><metadata name="BambuStudio:3mfVersion">1</metadata>')
    root = head + f'<resources>{"".join(objects)}</resources><build p:UUID="{uuid.uuid4()}">{"".join(items)}</build></model>'
    sub = head + f'<resources>{"".join(meshes)}</resources><build/></model>'
    plate_meta = {p["id"]: p for p in proj.plates}
    plate_xml = []
    for p in range(1, n_plates + 1):
        meta = plate_meta.get(p, {}).get("meta", {})
        maps = meta.get("filament_maps") or default_maps or " ".join("1" for _ in range(n_fil))
        plate_xml.append(f'<plate><metadata key="plater_id" value="{p}"/>'
                         f'<metadata key="plater_name" value="{_esc(plate_meta.get(p, {}).get("name", ""))}"/>'
                         f'<metadata key="locked" value="false"/>'
                         f'<metadata key="filament_map_mode" value="{_esc(meta.get("filament_map_mode", "Auto For Flush"))}"/>'
                         f'<metadata key="filament_maps" value="{maps}"/>' + "".join(instances[p]) + "</plate>")
    cfg = '<?xml version="1.0" encoding="UTF-8"?><config>' + "".join(obj_cfg) + "".join(plate_xml) + \
          "<assemble>" + "".join(assemble) + "</assemble></config>"
    for key in ("wipe_tower_x", "wipe_tower_y"):
        if isinstance(settings.get(key), list) and settings[key]:
            settings[key] = (settings[key] * n_plates)[:n_plates]
    rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Target="{}" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", tfiles.get("[Content_Types].xml") or
                   '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr("_rels/.rels", rels.format("/3D/3dmodel.model"))
        z.writestr("3D/3dmodel.model", root)
        z.writestr("3D/_rels/3dmodel.model.rels", rels.format("/3D/Objects/object_1.model"))
        z.writestr("3D/Objects/object_1.model", sub)
        z.writestr("Metadata/model_settings.config", cfg)
        z.writestr("Metadata/project_settings.config", json.dumps(settings, indent=4))
    return n_parts
