"""Scene kit: build a model as named mesh parts, each on a filament slot, without Blender in the loop.

Z is up; units are model units (metres for architecture). One run writes, beside the script:
  <name>.glb          one node per part under its group, one material per filament slot (Y-up)
  <name>.scene.json   parts, slots, triangle counts, bounds
  --png               <name>_<view>.png quick renders (headless Blender workbench, a few seconds)
  --print             <name>_<slot>.stl per filament in mm, overlaps resolved by palette order
  --blend             <name>.blend for inspection in Blender
  --check             --print, then golem.printcheck for each configured nozzle (a viewer overlay)
  --variant <label>   write <name>.lod-<label>.* instead, registered in <name>.lods.json (see golem.lod)

    from golem.scene import Scene, box
    sc = Scene("house", {"white": "#f1efe9", "gray": "#5b5f66"})
    sc.add("walls/main", box(-4, -3, 0, 4, 3, 6), "white")
    sc.finish()
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import trimesh
from shapely import affinity
from shapely.geometry import Polygon, box as sbox
from shapely.ops import unary_union

ZUP_TO_YUP = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]], dtype=float)


# ---------- primitives: watertight trimesh.Trimesh, Z up ----------

def box(x0, y0, z0, x1, y1, z1):
    lo = np.minimum([x0, y0, z0], [x1, y1, z1]); hi = np.maximum([x0, y0, z0], [x1, y1, z1])
    m = trimesh.creation.box(extents=hi - lo)
    m.apply_translation((lo + hi) / 2)
    return m


def _extrude(shape, h):
    """Extrude a Polygon or MultiPolygon (holes allowed) by h; empty shapes give None."""
    shape = shape.buffer(0)
    polys = [shape] if isinstance(shape, Polygon) else list(getattr(shape, "geoms", []))
    polys = [p for p in polys if isinstance(p, Polygon) and p.area > 1e-9]
    if not polys:
        return None
    return trimesh.util.concatenate([trimesh.creation.extrude_polygon(p, h) for p in polys])


def prism(poly, z0, z1):
    """Extrude a 2D footprint (xy list, Polygon or MultiPolygon, holes allowed) from z0 to z1."""
    p = poly if hasattr(poly, "geom_type") else Polygon(poly)
    m = _extrude(p, z1 - z0)
    if m is not None:
        m.apply_translation([0, 0, z0])
    return m


def hull(points):
    """Convex hull of 3D points: roofs, hips, wedges."""
    return trimesh.convex.convex_hull(np.asarray(points, dtype=float))


def cyl(x, y, z0, z1, r, sections=16):
    m = trimesh.creation.cylinder(radius=r, height=z1 - z0, sections=sections)
    m.apply_translation([x, y, (z0 + z1) / 2])
    return m


def cone(x, y, z0, z1, r, sections=16):
    m = trimesh.creation.cone(radius=r, height=z1 - z0, sections=sections)
    m.apply_translation([x, y, z0])
    return m


def ball(x, y, z, r, subdiv=2, squash=1.0):
    m = trimesh.creation.icosphere(subdivisions=subdiv, radius=r)
    m.apply_scale([1, 1, squash])
    m.apply_translation([x, y, z])
    return m


def lathe(profile, x, y, z0, sections=16):
    """Turned shape (posts, balusters) from (radius, height) pairs, bottom to top."""
    m = trimesh.creation.revolve(np.asarray(profile, float), sections=sections)
    m.apply_translation([x, y, z0])
    return m


def beam(p0, p1, w, h=None):
    """A rectangular bar from 3D point p0 to p1 (rails, braces, joists)."""
    p0 = np.asarray(p0, float); p1 = np.asarray(p1, float)
    d = p1 - p0; L = float(np.linalg.norm(d))
    m = trimesh.creation.box(extents=[w, h or w, L])
    m.apply_transform(trimesh.geometry.align_vectors([0, 0, 1.0], d / L))
    m.apply_translation((p0 + p1) / 2)
    return m


FONT = "/System/Library/Fonts/Supplemental/Arial Rounded Bold.ttf"


def text2d(text, size, font=None):
    """Text as shapely polygons, baseline at y=0, starting at x=0. size is the em height."""
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import TextPath
    from shapely.geometry import Polygon
    f = font or (FONT if os.path.exists(FONT) else None)
    path = TextPath((0, 0), text, size=size, prop=FontProperties(fname=f) if f else FontProperties(weight="bold"))
    shape = None
    for ring in path.to_polygons():
        if len(ring) < 3:
            continue
        p = Polygon(ring).buffer(0)
        shape = p if shape is None else shape.symmetric_difference(p)   # even-odd: counters become holes
    return shape


def wrap_text(text, center, radius, theta, z, size, depth, embed=0.1, font=None):
    """Raised text wrapped round a vertical cylinder, centred on angle theta (radians, CCW from +x)
    and height z, reading left to right from outside. depth stands proud of the surface."""
    shape = text2d(text, size, font)
    x0, y0, x1, y1 = shape.bounds
    polys = getattr(shape, "geoms", [shape])
    m = trimesh.util.concatenate([trimesh.creation.extrude_polygon(p, depth + embed) for p in polys])
    v, f = trimesh.remesh.subdivide_to_size(m.vertices, m.faces, max_edge=radius * 0.03)
    u = v[:, 0] - (x0 + x1) / 2
    h = v[:, 1] - (y0 + y1) / 2
    r = radius - embed + v[:, 2]
    a = theta + u / radius
    out = np.column_stack([center[0] + r * np.cos(a), center[1] + r * np.sin(a), z + h])
    return trimesh.Trimesh(out, f, process=True)


class Wall:
    """A vertical plane from p0 to p1 (xy). Its outward normal is the right-hand side of p0->p1,
    so walking a footprint counterclockwise gives outward normals."""

    def __init__(self, p0, p1):
        self.p0 = np.asarray(p0, float); self.p1 = np.asarray(p1, float)
        d = self.p1 - self.p0
        self.length = float(np.linalg.norm(d))
        self.u = d / self.length
        self.n = np.array([self.u[1], -self.u[0]])

    def at(self, s, off=0.0):
        return self.p0 + self.u * s + self.n * off

    def panel(self, shape2d, off0, off1):
        """A 2D shape drawn in wall coords (x along the wall, y = height) as a slab between
        normal offsets off0 and off1."""
        m = _extrude(shape2d, off1 - off0)
        if m is None:
            return None
        T = np.eye(4)
        T[:3, 0] = [self.u[0], self.u[1], 0]
        T[:3, 1] = [0, 0, 1]
        T[:3, 2] = [self.n[0], self.n[1], 0]
        T[:3, 3] = [self.p0[0] + self.n[0] * off0, self.p0[1] + self.n[1] * off0, 0]
        m.apply_transform(T)
        if not m.is_volume or m.volume < 0:
            m.invert()
        return m

    def rect(self, s0, s1, z0, z1, off0, off1):
        return self.panel(sbox(s0, z0, s1, z1), off0, off1)


def frame2d(x0, y0, x1, y1, t):
    """A rectangular ring (window trim)."""
    return sbox(x0, y0, x1, y1).difference(sbox(x0 + t, y0 + t, x1 - t, y1 - t))


def holes_row(x0, y0, x1, y1, pitch, hole_w, margin_y=0.0):
    """A solid band with a row of openings: baluster rails, spindle friezes."""
    band = sbox(x0, y0, x1, y1)
    n = max(1, int((x1 - x0) / pitch))
    step = (x1 - x0) / n
    cut = [sbox(x0 + step * (i + 0.5) - hole_w / 2, y0 + margin_y,
                x0 + step * (i + 0.5) + hole_w / 2, y1 - margin_y) for i in range(n)]
    return band.difference(unary_union(cut))


def lattice2d(x0, y0, x1, y1, pitch, slat, border):
    """Diamond lattice skirt: a frame with 45 degree slats."""
    inner = sbox(x0 + border, y0 + border, x1 - border, y1 - border)
    hole = (pitch - slat) / 2 ** 0.5
    sq = affinity.rotate(sbox(-hole / 2, -hole / 2, hole / 2, hole / 2), 45)
    holes = []
    cx = x0 - pitch
    while cx < x1 + pitch:
        cy = y0 - pitch
        while cy < y1 + pitch:
            holes.append(affinity.translate(sq, cx, cy))
            holes.append(affinity.translate(sq, cx + pitch / 2, cy + pitch / 2))
            cy += pitch
        cx += pitch
    return sbox(x0, y0, x1, y1).difference(unary_union(holes).intersection(inner))


# ---------- scene ----------

def _rgba(h):
    """sRGB hex to the linear RGBA that glTF's baseColorFactor holds."""
    h = h.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb] + [1.0]


def _flag(name):
    return name in sys.argv[1:]


def _opt(name):
    a = sys.argv[1:]
    return a[a.index(name) + 1] if name in a[:-1] else None


def _to_manifolds(mesh):
    import manifold3d as mf
    out = []
    from golem.lod import _bodies    # trimesh's split needs networkx for its repair pass
    for body in _bodies(mesh):
        if not body.is_watertight:
            if len(body.vertices) < 4:
                continue          # a sliver with no volume to print
            try:
                body = trimesh.convex.convex_hull(body)
            except Exception:
                continue          # coplanar or degenerate: nothing printable
            if body.volume < 1e-9:
                continue
        try:
            out.append(_manifold(mf, body))
        except mf.ManifoldError:   # watertight to trimesh but not to manifold: merge close vertices, else hull it
            body = body.copy()
            body.merge_vertices(digits_vertex=6)
            try:
                out.append(_manifold(mf, body))
            except mf.ManifoldError:
                try:
                    out.append(_manifold(mf, trimesh.convex.convex_hull(body)))
                    print(f"  note: a body of {len(body.faces)} faces was not manifold; printed as its convex hull")
                except Exception:
                    pass          # flat or degenerate: nothing printable
    return out


def _manifold(mf, body):
    return mf.Manifold(mf.Mesh(vert_properties=np.asarray(body.vertices, np.float32),
                               tri_verts=np.asarray(body.faces, np.uint32)))


def slot_solids(by_slot):
    """{slot: [meshes]} in priority order -> {slot: one solid trimesh}; an earlier slot wins overlaps."""
    import manifold3d as mf
    claimed, out = None, {}
    for slot, meshes in by_slot.items():
        bodies = [b for m in meshes for b in _to_manifolds(m)]
        if not bodies:
            continue
        raw = mf.Manifold.batch_boolean(bodies, mf.OpType.Add)
        mine = raw - claimed if claimed is not None else raw
        claimed = raw if claimed is None else claimed + raw
        res = mine.to_mesh()
        out[slot] = trimesh.Trimesh(np.asarray(res.vert_properties)[:, :3], np.asarray(res.tri_verts))
    return out


class Part:
    __slots__ = ("name", "mesh", "slot", "group")

    def __init__(self, name, mesh, slot, group):
        self.name, self.mesh, self.slot, self.group = name, mesh, slot, group


class Scene:
    """Parts on filament slots. Palette order is print priority: an earlier slot wins overlaps."""

    def __init__(self, name, palette, unit="m", palettes=None, filaments=None, meta=None):
        """palette is the true colors, one material per slot. unit names the model unit for the viewer's ruler.

        palettes are named alternate colorings the viewer can switch to, {label: {slot: "#hex" or
        {"name": ..., "color": "#hex"}}}: the spools on hand, a night scheme, a client's brand.
        filaments is shorthand for palettes["print"]. meta is extra JSON for the viewer, stored in the
        GLB's scene extras (golem.gridfinity puts part roles there)."""
        self.meta = dict(meta or {})
        self.name = name
        self.palette = dict(palette)
        self.unit = unit
        self.palettes = {k: {s: (v if isinstance(v, dict) else {"color": v}) for s, v in p.items()}
                         for k, p in {**(palettes or {}), **({"print": filaments} if filaments else {})}.items()}
        self.mm_per_unit = None
        self.source = None   # golem.part.script_source()
        self.cad = None      # face table of a CAD part (golem.brep)
        self.parts: list[Part] = []
        self._names: set[str] = set()
        self.t0 = time.time()

    def add(self, name, mesh, slot):
        if slot not in self.palette:
            raise KeyError(f"unknown slot {slot!r}; palette has {list(self.palette)}")
        if isinstance(mesh, (list, tuple)):
            mesh = [m for m in mesh if m is not None]
            if not mesh:
                return None
            mesh = trimesh.util.concatenate(mesh)
        base, i = name, 2
        while name in self._names:
            name = f"{base}.{i}"; i += 1
        self._names.add(name)
        group = name.split("/")[0] if "/" in name else "misc"
        self.parts.append(Part(name, mesh, slot, group))
        return mesh

    def bounds(self):
        b = np.array([p.mesh.bounds for p in self.parts])
        return b[:, 0].min(0), b[:, 1].max(0)

    def write_info(self, path):
        """<name>.scene.json: what the print checks need to know beside the GLB."""
        lo, hi = self.bounds()
        Path(path).write_text(json.dumps({
            "name": self.name, "palette": self.palette, "palettes": self.palettes, "unit": self.unit,
            "mm_per_unit": self.mm_per_unit, "bounds": [lo.tolist(), hi.tolist()],
            "triangles": sum(len(p.mesh.faces) for p in self.parts), "built": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "parts": [{"name": p.name, "slot": p.slot, "tris": len(p.mesh.faces)} for p in self.parts],
            "source": self.source, "cad": self.cad,
        }, indent=1))

    def export_glb(self, path):
        sc = trimesh.Scene()
        mats = {
            s: trimesh.visual.material.PBRMaterial(
                name=s, baseColorFactor=_rgba(c), metallicFactor=0.0, roughnessFactor=0.9)
            for s, c in self.palette.items()
        }
        sc.metadata.update({**self.meta, "unit": self.unit, "palettes": self.palettes})
        if self.mm_per_unit:
            sc.metadata["mm_per_unit"] = self.mm_per_unit
        groups = set()
        for p in self.parts:
            if p.group not in groups:
                sc.graph.update(frame_from=sc.graph.base_frame, frame_to=p.group, matrix=np.eye(4))
                groups.add(p.group)
            m = p.mesh.copy()
            m.apply_transform(ZUP_TO_YUP)
            if "_face" not in m.vertex_attributes:   # CAD meshes already split their edges
                try:
                    m = m.smooth_shaded
                except Exception:
                    pass
            m.visual = trimesh.visual.TextureVisuals(material=mats[p.slot])
            sc.add_geometry(m, node_name=p.name, geom_name=p.name, parent_node_name=p.group)
        Path(path).write_bytes(trimesh.exchange.gltf.export_glb(sc, include_normals=True))

    def export_print(self, out_dir, mm_per_unit, stem=None):
        """One watertight STL per slot in mm. Earlier slots win where bodies overlap."""
        written = []
        by_slot = {s: [p.mesh for p in self.parts if p.slot == s] for s in self.palette}
        for slot, tm in slot_solids(by_slot).items():
            tm.apply_scale(mm_per_unit)
            f = Path(out_dir) / f"{stem or self.name}_{slot}.stl"
            tm.export(f)
            written.append((slot, f, tm.volume / 1000.0))
        return written

    def finish(self, out_dir=None, mm_per_unit=None, views=("iso",)):
        """Write the outputs the command line asks for and print a summary.

        mm_per_unit is the physical output scale (a print, a laser cut, a scale model); it sizes the
        --print STLs and the viewer's ruler. --variant <label> writes <name>.lod-<label>.glb instead
        and registers it as a level of detail."""
        out = Path(out_dir or os.path.dirname(os.path.abspath(sys.argv[0])))
        out.mkdir(parents=True, exist_ok=True)
        variant = _opt("--variant")
        stem = f"{self.name}.lod-{variant}" if variant else self.name
        glb = out / f"{stem}.glb"
        self.mm_per_unit = mm_per_unit
        from golem.part import script_source
        self.source = self.source or script_source(out)
        self.export_glb(glb)
        lo, hi = self.bounds()
        tris = sum(len(p.mesh.faces) for p in self.parts)
        if variant:
            from golem.lod import record
            record(out / f"{self.name}.glb", variant, tris, args=[a for a in sys.argv[1:] if a != "--variant" and a != variant])
        self.write_info(out / f"{stem}.scene.json")
        size = hi - lo
        print(f"{self.name}: {len(self.parts)} parts, {tris} tris, "
              f"{size[0]:.2f} x {size[1]:.2f} x {size[2]:.2f} -> {glb} ({time.time() - self.t0:.1f}s)")
        from golem.review import viewer_url
        if viewer_url(glb):
            print(f"  review: {viewer_url(glb)}")
        if _flag("--png"):
            for f in render(glb, views):
                print(f"  png: {f}")
        if (_flag("--print") or _flag("--check")) and mm_per_unit:
            for slot, f, cm3 in self.export_print(out, mm_per_unit, stem):
                print(f"  print {slot}: {f.name} {cm3:.1f} cm3")
        if _flag("--check") and mm_per_unit:
            from golem.printcheck import check, nozzles_from_config
            for nz in nozzles_from_config():
                totals, top = check(glb, nz)
                worst = ", ".join(p for p, _ in top[:4])
                print(f"  check {nz:g} mm nozzle: {totals['red']:.0f} mm2 too thin, "
                      f"{totals['amber']:.0f} mm2 single-line, {totals['seam']:.0f} mm2 color seams" + (f" (worst: {worst})" if worst else ""))
        if _flag("--check") and mm_per_unit:
            from golem.swaps import analyze
            r = analyze(glb)
            print(f"  swaps: {r['total_one']} on one nozzle" + (f", {r['total']} + {r['total_switches']} nozzle switches on {r['extruders']}" if r["extruders"] > 1 else ""))
            from golem.overhang import check as supports
            o = supports(glb)
            worst = ", ".join(p["part"] for p in o["parts"][:4])
            print(f"  supports: {o['overhang_mm2']:.0f} mm2 overhang, {o['ceiling_mm2']:.0f} mm2 ceiling past a {o['bridge_mm']:g} mm bridge"
                  + (f" (worst: {worst})" if worst else ""))
        if _flag("--blend"):
            print(f"  blend: {to_blend(glb)}")
        return glb


# ---------- Blender, headless ----------

def _config_value(key):
    cfg = Path(os.environ.get("GOLEM_HOME", Path.home() / ".golem")) / "config.md"
    if not cfg.exists():
        return None
    m = re.search(rf"^- {key}: `([^`]+)`", cfg.read_text(), re.M)
    return m.group(1) if m else None


def _blender():
    return _config_value("Blender") or "/Applications/Blender.app/Contents/MacOS/Blender"


def to_blend(glb):
    blend = str(Path(glb).with_suffix(".blend"))
    expr = ("import bpy;bpy.ops.wm.read_factory_settings(use_empty=True);"
            f"bpy.ops.import_scene.gltf(filepath={str(glb)!r});"
            f"bpy.ops.wm.save_as_mainfile(filepath={blend!r})")
    r = subprocess.run([_blender(), "-b", "--python-expr", expr], capture_output=True, text=True)
    return blend if r.returncode == 0 else None


_RENDER = r'''
import bpy, math, sys, mathutils
glb, stem, views, res = sys.argv[sys.argv.index("--")+1:]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=glb)
sc = bpy.context.scene
objs = [o for o in sc.objects if o.type == "MESH"]
pts = [o.matrix_world @ mathutils.Vector(c) for o in objs for c in o.bound_box]
lo = mathutils.Vector([min(p[i] for p in pts) for i in range(3)])
hi = mathutils.Vector([max(p[i] for p in pts) for i in range(3)])
ctr = (lo + hi) / 2; rad = (hi - lo).length / 2
sc.render.engine = "BLENDER_WORKBENCH"
sh = sc.display.shading
sh.light = "STUDIO"; sh.color_type = "MATERIAL"
sh.show_shadows = True; sh.show_cavity = True; sh.cavity_type = "BOTH"
sh.show_object_outline = True
sc.display.shadow_shift = 0.1
sc.render.resolution_x = int(res); sc.render.resolution_y = int(int(res) * 0.7)
sc.view_settings.view_transform = "Standard"
sh.background_type = "VIEWPORT"; sh.background_color = (0.93, 0.94, 0.96)
w = bpy.data.worlds.new("w"); sc.world = w; w.color = (0.93, 0.94, 0.96)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam)
sc.camera = cam; cam.data.lens = 50
dirs = {"iso": (1, -1, 0.8), "front": (1, 0, 0.25), "back": (-1, 0.3, 0.6), "south": (0.2, -1, 0.35),
        "north": (0.3, 1, 0.5), "top": (0.0001, 0, 1), "porch": (1, -0.7, 0.18)}
for v in views.split(","):
    d = mathutils.Vector(dirs.get(v, (1, -1, 0.8))).normalized()
    dist = rad / math.tan(cam.data.angle / 2) * (1.05 if v != "porch" else 0.55)
    cam.location = ctr + d * dist
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    sc.render.filepath = f"{stem}_{v}.png"
    bpy.ops.render.render(write_still=True)
'''


def render(glb, views=("iso",), res=1400):
    """Quick workbench renders of a GLB; returns the PNG paths."""
    stem = str(Path(glb).with_suffix(""))
    script = Path(glb).with_name(".render_tmp.py")
    script.write_text(_RENDER)
    try:
        subprocess.run([_blender(), "-b", "--factory-startup", "--python", str(script), "--",
                        str(glb), stem, ",".join(views), str(res)],
                       capture_output=True, text=True, check=True)
    finally:
        script.unlink(missing_ok=True)
    return [f"{stem}_{v}.png" for v in views]


if __name__ == "__main__":
    # python -m golem.scene render model.glb iso,front   |   python -m golem.scene blend model.glb
    cmd, glb = sys.argv[1], sys.argv[2]
    if cmd == "render":
        print("\n".join(render(glb, tuple((sys.argv[3] if len(sys.argv) > 3 else "iso").split(",")))))
    elif cmd == "blend":
        print(to_blend(glb))
