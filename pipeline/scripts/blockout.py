"""Build a named, scaled blockout .blend from a spec: one object per part, materials from the spec.

Usage (from the project root):
  python .agents/skills/blender-core/scripts/run_in_blender.py pipeline/scripts/blockout.py -- \\
      --spec assets/<name>/spec.json [--out assets/<name>/<name>.blend] [--force]

Each part becomes a mesh object (object and mesh named exactly like the part) built from its primitive, sized so
that after rotating by `rotation_deg` its bounding box is `size` x `dimensions_m`, and placed at `position`.
Primitives start upright: cylinder/cone axis along Z, torus flat in XY (hole along Z), plane flat in XY.
`taper` (cone only) = top radius / bottom radius: 0 = point, 0.6 = a pot narrower at the top, 1.3 = wider. Blender units = meters, Z up, the
asset's front faces -Y, base at Z = 0. `mirror_x` parts get a Mirror modifier (X) around the asset center line.
Radial segments come from the spec; when it gives none, they are picked to fit the part's tri_budget.
Materials are Principled BSDF with the spec's base_color / roughness / metallic.

Refuses to overwrite an existing .blend unless --force (it would destroy modeling work).
Prints one JSON line: per part tris vs budget, and errors.
"""
import json
import math
import os
import sys

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".agents", "skills",
                                "blender-core", "scripts"))
import _bpyx as bx  # noqa: E402


def _srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_to_linear(hex_color):
    h = hex_color.lstrip("#")
    return tuple(_srgb_to_linear(int(h[i:i + 2], 16) / 255) for i in (0, 2, 4)) + (1.0,)


def _torus(bm, major_segments, minor_segments):
    """Torus in the XY plane: outer diameter 1, tube radius 0.15 (normalized later)."""
    rows = []
    for i in range(major_segments):
        a = 2 * math.pi * i / major_segments
        ring = []
        for j in range(minor_segments):
            b = 2 * math.pi * j / minor_segments
            r = 0.35 + 0.15 * math.cos(b)
            ring.append(bm.verts.new((r * math.cos(a), r * math.sin(a), 0.15 * math.sin(b))))
        rows.append(ring)
    for i in range(major_segments):
        a, b = rows[i], rows[(i + 1) % major_segments]
        for j in range(minor_segments):
            k = (j + 1) % minor_segments
            bm.faces.new((a[j], b[j], b[k], a[k]))


def _fit_segments(primitive, budget, segments):
    """Return (segments, rings) for a primitive; rings only matter for spheres and tori."""
    def cap(n):
        return max(3, min(64, int(n)))
    if primitive in ("cylinder", "cone"):
        per_seg = 4 if primitive == "cylinder" else 2  # cylinder 4s-4 tris, cone 2s-2 (caps triangulated)
        seg = segments or cap(min(16, (budget + per_seg) // per_seg))
        return seg, 0
    if primitive in ("uv_sphere", "torus"):
        seg = segments or cap(min(16, math.sqrt(max(budget, 18) / 2)))
        # uv sphere: 2*s*(rings-1) tris; torus: 2*s*rings tris
        rings = int(budget // (2 * seg)) + (1 if primitive == "uv_sphere" else 0)
        return seg, max(3, min(seg // 2 if primitive == "uv_sphere" else 12, rings))
    return segments or 0, 0


def build_mesh(part):
    """Unit-size primitive (bbox 1 x 1 x 1, flat for plane) centered on the origin."""
    prim = part["primitive"]
    budget = part["tri_budget"] // (2 if part.get("mirror_x") else 1)
    seg, rings = _fit_segments(prim, budget, part.get("segments"))
    bm = bmesh.new()
    if prim == "cube":
        bmesh.ops.create_cube(bm, size=1.0)
    elif prim == "cylinder":
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg, radius1=0.5, radius2=0.5, depth=1.0)
    elif prim == "cone":
        top = 0.5 * part.get("taper", 0.0)  # taper = top radius / bottom radius; 0 = pointed
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg, radius1=0.5, radius2=top, depth=1.0)
    elif prim == "uv_sphere":
        bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=rings, radius=0.5)
    elif prim == "ico_sphere":
        bmesh.ops.create_icosphere(bm, subdivisions=1 if budget < 80 else 2, radius=0.5)
    elif prim == "torus":
        _torus(bm, seg, rings)
    elif prim == "plane":
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5)
    else:
        raise ValueError(f"unknown primitive {prim!r}")
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)  # cone tip
    fit_to(bm, Vector((1.0, 1.0, 1.0)))  # unit bbox (flat axes stay flat)
    return bm


def rotation(part):
    return Euler([math.radians(a) for a in part.get("rotation_deg", [0, 0, 0])], "XYZ").to_matrix()


def local_extent(rot, target):
    """Size of the unrotated part whose rotated bounding box is `target`.

    A box of size s rotated by R has a bounding box |R| s, so s = |R|^-1 target. Scaling after rotation instead
    would shear thin tilted parts (a rod would become a slab). Falls back to target when |R| can't be inverted
    (e.g. exactly 45 degrees) or gives a non-positive size.
    """
    a = Matrix([[abs(rot[i][j]) for j in range(3)] for i in range(3)])
    try:
        s = a.inverted() @ target
    except ValueError:
        return target, False
    if min(s) <= 1e-6:
        return target, False
    return s, True


def fit_to(bm, extent):
    """Scale and center the bmesh so its bbox has the given world extent (flat axes stay flat)."""
    lo = Vector([min(v.co[i] for v in bm.verts) for i in range(3)])
    hi = Vector([max(v.co[i] for v in bm.verts) for i in range(3)])
    size, center = hi - lo, (hi + lo) / 2
    scale = [extent[i] / size[i] if size[i] > 1e-9 else 1.0 for i in range(3)]
    m = Matrix.Diagonal(scale + [1.0]) @ Matrix.Translation(-center)
    bmesh.ops.transform(bm, matrix=m, verts=bm.verts)


def make_material(m):
    mat = bpy.data.materials.new(m["name"])
    if hasattr(mat, "use_nodes") and not mat.use_nodes:  # pre-5.0 only; 5.0+ always has nodes
        mat.use_nodes = True
    bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        raise RuntimeError("new material has no Principled BSDF")
    color = hex_to_linear(m["base_color"])
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Roughness"].default_value = m.get("roughness", 0.5)
    bsdf.inputs["Metallic"].default_value = m.get("metallic", 0.0)
    mat.diffuse_color = color  # viewport/solid view colour
    return mat


def run(spec="", out="", force=False, **_):
    spec_path = os.path.abspath(bpy.path.abspath(spec))
    with open(spec_path, encoding="utf-8") as f:
        s = json.load(f)
    out = os.path.abspath(bpy.path.abspath(out)) if out else os.path.join(os.path.dirname(spec_path), f"{s['name']}.blend")
    if os.path.exists(out) and not force:
        return {"ok": False, "errors": [f"{out} exists; it may hold modeling work. Use --force to replace it."]}
    d = s["dimensions_m"]
    dims = Vector((d["x"], d["y"], d["z"]))

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    mats = {m["name"]: make_material(m) for m in s["materials"]}

    parts, errors, notes = [], [], []
    for p in s["parts"]:
        bm = build_mesh(p)
        target = Vector([p["size"][i] * dims[i] for i in range(3)])
        rot = rotation(p)
        local, exact = local_extent(rot, target)
        bmesh.ops.transform(bm, matrix=Matrix.Diagonal(list(local) + [1.0]), verts=bm.verts)
        bmesh.ops.transform(bm, matrix=rot.to_4x4(), verts=bm.verts)
        fit_to(bm, target)  # exact for boxes; snaps round shapes to the target bbox
        if not exact and any(abs(a) > 1e-6 for a in p.get("rotation_deg", [0, 0, 0])):
            notes.append(f"{p['name']}: rotation can't be undone for this size; stretched to fit (check the shape)")
        pos = Vector([p["position"][0] * dims.x, p["position"][1] * dims.y, p["position"][2] * dims.z])
        if p.get("mirror_x"):  # object origin on the center line so the Mirror modifier mirrors across it
            bmesh.ops.translate(bm, vec=Vector((pos.x, 0, 0)), verts=bm.verts)
            pos.x = 0.0
        mesh = bpy.data.meshes.new(p["name"])
        bm.to_mesh(mesh)
        bm.free()
        ob = bpy.data.objects.new(p["name"], mesh)
        scene.collection.objects.link(ob)
        ob.location = pos
        mesh.materials.append(mats[p["material"]])
        if p.get("mirror_x"):
            mod = ob.modifiers.new("Mirror", "MIRROR")
            mod.use_axis = (True, False, False)
            mod.use_clip = False
        if ob.name != p["name"]:
            errors.append(f"object name clash: {p['name']!r} became {ob.name!r}")
        bpy.context.view_layer.update()
        tris = bx.mesh_tris(ob)
        parts.append({"name": p["name"], "tris": tris, "budget": p["tri_budget"], "over": tris > p["tri_budget"]})

    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=out)
    total = sum(x["tris"] for x in parts)
    over = [x["name"] for x in parts if x["over"]]
    return {"ok": not errors, "blend": out, "parts": parts, "tris_total": total,
            "tri_budget_total": s["tri_budget_total"], "over_budget": over, "errors": errors, "notes": notes,
            "next": "Refine each part within its budget, then run budget_report.py."}


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--spec", required=True)
    p.add_argument("--out", default="")
    p.add_argument("--force", action="store_true")
    try:
        result = run(**vars(p.parse_args(bx.argv())))
    except Exception as ex:  # report, don't dump a traceback into agent context
        result = {"ok": False, "errors": [f"{type(ex).__name__}: {ex}"]}
    bx.emit(result)
    if bpy.app.background and not result["ok"]:
        sys.exit(1)
