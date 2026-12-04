"""Export the asset in a .blend as a Three.js-ready GLB (glTF 2.0 binary, +Y up).

Works on temporary copies, so the scene itself is never modified (safe in a live session):
copies get modifiers applied, all transforms baked into the mesh (node transforms = identity),
and the whole asset moved so its origin is at the base-center (or center).
Checks materials first and refuses to export if any rule fails:
Principled BSDF only, image textures only (bake procedural nodes first), power-of-two image sizes.
Compression (Meshopt/Draco) and KTX2 happen later in optimize.py, not here.

Usage (from the project root):
  python .agents/skills/blender-core/scripts/run_in_blender.py --blend assets/<name>/<name>.blend \\
      pipeline/scripts/export_glb.py -- --out assets/<name>/<name>.raw.glb [--origin base_center|center|keep]
      [--objects Body Lid]
  MCP: import export_glb; print(export_glb.run(out="//<name>.raw.glb"))
Default objects: every visible, renderable mesh. Result JSON: ok, out, bytes, objects, tris, materials,
origin_offset_m, glb (summary), errors [{code, where, msg}], warnings.
"""
import os
import sys

import bpy
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", ".agents", "skills", "blender-core", "scripts"))
import _bpyx as bx  # noqa: E402
import glb  # noqa: E402

ALLOWED_NODES = {"OUTPUT_MATERIAL", "BSDF_PRINCIPLED", "TEX_IMAGE", "NORMAL_MAP", "SEPARATE_COLOR",
                 "SEPARATE_RGB", "UVMAP", "TEX_COORD", "MAPPING", "VERTEX_COLOR", "ATTRIBUTE",
                 "REROUTE", "FRAME"}
EXPORT_OPTIONS = dict(export_format="GLB", use_selection=True, export_yup=True, export_apply=True,
                      export_texcoords=True, export_normals=True, export_materials="EXPORT",
                      export_image_format="AUTO", export_cameras=False, export_lights=False,
                      export_animations=False, export_skins=False, export_morph=False, export_extras=False,
                      export_draco_mesh_compression_enable=False, export_meshopt_compression_enable=False)


def _pot(n):
    return n > 0 and n & (n - 1) == 0


def _upstream(tree, node, seen):
    for inp in node.inputs:
        for link in inp.links:
            if link.from_node not in seen:
                seen.add(link.from_node)
                _upstream(tree, link.from_node, seen)
    return seen


def check_material(mat, errs, warns):
    """Append rule violations for one material. Returns True if it uses a normal map."""
    def e(code, msg):
        errs.append({"code": code, "where": mat.name, "msg": msg})

    tree = mat.node_tree
    out = tree and next((n for n in tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None)
    out = out or (tree and bx.node(tree, "OUTPUT_MATERIAL"))
    if not out or not out.inputs["Surface"].links:
        e("no_output", "material has no connected Material Output")
        return False
    surface = out.inputs["Surface"].links[0].from_node
    if surface.type != "BSDF_PRINCIPLED":
        e("not_principled", f"Surface is fed by {surface.type}; use Principled BSDF")
    used = _upstream(tree, out, set()) - {surface}
    for n in tree.nodes:  # "glTF Material Output" group (occlusion etc.) is a second output
        if n.type == "GROUP" and n.node_tree and "gltf" in n.node_tree.name.lower():
            used |= _upstream(tree, n, set())
    bad = sorted({n.type for n in used if n.type not in ALLOWED_NODES
                  and not (n.type == "GROUP" and n.node_tree and "gltf" in n.node_tree.name.lower())})
    if bad:
        e("procedural_node", f"unsupported nodes {bad}; bake them to an image texture first")
    for n in used:
        if n.type != "TEX_IMAGE":
            continue
        img = n.image
        if img is None:
            e("missing_image", f"image texture node '{n.name}' has no image")
        elif not all(img.size):
            e("missing_image", f"image '{img.name}' has no pixels (file missing?)")
        elif not (_pot(img.size[0]) and _pot(img.size[1])):
            e("npot_texture", f"image '{img.name}' is {img.size[0]}x{img.size[1]}; sizes must be powers of two")
    return any(n.type == "NORMAL_MAP" for n in used)


def _gather(names):
    if names:
        missing = [n for n in names if n not in bpy.data.objects]
        if missing:
            raise KeyError(f"objects not found: {missing}")
        obs = [bpy.data.objects[n] for n in names]
    else:
        obs = [o for o in bpy.context.scene.objects if o.type == "MESH" and o.visible_get() and not o.hide_render]
    return [o for o in obs if o.type == "MESH"]


def _baked_copy(ob, depsgraph, col):
    """New object with evaluated mesh in world space, identity transform, same material slots."""
    eo = ob.evaluated_get(depsgraph)
    me = bpy.data.meshes.new_from_object(eo, preserve_all_data_layers=True, depsgraph=depsgraph)
    mw = ob.matrix_world.copy()
    me.transform(mw)
    if mw.determinant() < 0:
        me.flip_normals()
    for i, slot in enumerate(ob.material_slots):
        if i < len(me.materials):
            me.materials[i] = slot.material
    cp = bpy.data.objects.new(ob.name + ".__export", me)
    col.objects.link(cp)
    return cp


def run(out="", objects=None, origin="base_center", **_):
    bx.object_mode()
    bpy.context.view_layer.update()  # matrix_world is stale until the scene is evaluated
    errs, warns = [], []
    obs = _gather(objects)
    if not obs:
        raise ValueError("no visible mesh objects to export")
    mats, normal_maps = {}, False
    for ob in obs:
        slots = [s.material for s in ob.material_slots]
        if not slots or any(m is None for m in slots):
            errs.append({"code": "no_material", "where": ob.name, "msg": "every material slot needs a material"})
        for m in slots:
            if m is not None and m.name not in mats:
                mats[m.name] = m
                normal_maps |= check_material(m, errs, warns)
    if len(mats) > 1:
        warns.append(f"{len(mats)} materials = at least {len(mats)} draw calls (fine within the class materials_max)")
    if errs:
        return {"ok": False, "errors": errs, "warnings": warns, "objects": [o.name for o in obs]}

    out = os.path.abspath(bpy.path.abspath(out)) if out else os.path.join(
        os.path.dirname(bpy.data.filepath) or os.getcwd(), "export.raw.glb")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    col = bpy.data.collections.new("__export_tmp")
    bpy.context.scene.collection.children.link(col)
    renamed, copies = {}, []
    try:
        copies = [_baked_copy(ob, depsgraph, col) for ob in obs]
        lo = Vector([min(v.co[i] for c in copies for v in c.data.vertices) for i in range(3)])
        hi = Vector([max(v.co[i] for c in copies for v in c.data.vertices) for i in range(3)])
        center = (lo + hi) / 2
        offset = {"base_center": Vector((-center.x, -center.y, -lo.z)), "center": -center,
                  "keep": Vector()}[origin]
        for ob, cp in zip(obs, copies):
            cp.data.transform(Matrix.Translation(offset))
            renamed[ob] = ob.name
            ob.name = ob.name + ".__orig"
            cp.name = renamed[ob]
            cp.data.name = renamed[ob]
        bx.select_only(copies)
        avail = set(bpy.ops.export_scene.gltf.get_rna_type().properties.keys())
        opts = {k: v for k, v in EXPORT_OPTIONS.items() if k in avail}
        if "export_tangents" in avail:
            opts["export_tangents"] = normal_maps
        skipped = sorted(set(EXPORT_OPTIONS) - avail)
        if skipped:
            warns.append(f"exporter options not in this Blender version (ignored): {skipped}")
        res = bpy.ops.export_scene.gltf(filepath=out, **opts)
        tris = sum(bx.mesh_tris(c, evaluated=False) for c in copies)
    finally:
        for cp in copies:
            me = cp.data
            bpy.data.objects.remove(cp)
            bpy.data.meshes.remove(me)
        bpy.data.collections.remove(col)
        for ob, name in renamed.items():
            ob.name = name
    ok = res == {"FINISHED"} and os.path.isfile(out)
    summary = glb.summary(glb.read(out)[0]) if ok else None
    return {"ok": ok, "out": out, "bytes": os.path.getsize(out) if ok else 0,
            "objects": [o.name for o in obs], "tris": tris, "materials": sorted(mats),
            "origin": origin, "origin_offset_m": bx.r(offset), "glb": summary,
            "errors": errs, "warnings": warns}


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--out", default="")
    p.add_argument("--objects", nargs="*", default=None)
    p.add_argument("--origin", default="base_center", choices=["base_center", "center", "keep"])
    try:
        result = run(**vars(p.parse_args(bx.argv())))
    except Exception as ex:  # report, don't dump a traceback into agent context
        result = {"ok": False, "errors": [{"code": "exception", "where": "", "msg": f"{type(ex).__name__}: {ex}"}]}
    bx.emit(result)
    if bpy.app.background and not result["ok"]:
        sys.exit(1)
