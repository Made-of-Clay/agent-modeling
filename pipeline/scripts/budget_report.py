"""Check the Blender scene against its spec.json and pipeline/budgets.json, part by part.

Run it before modeling (to see each part's budget) and after every part you add or change.
Counts evaluated triangles (modifiers included) per object, matched to spec parts by exact name.
Errors: spec_invalid, missing_part, part_over_budget, over_total, over_class_budget,
        subdivision (Subdivision Surface / Multires present), bevel_segments (over class limit).
Warnings: extra_object (visible mesh not in the spec; it would be exported), decimate_used, many_materials.

Usage (from the project root):
  python .agents/skills/blender-core/scripts/run_in_blender.py --blend assets/<name>/<name>.blend \\
      pipeline/scripts/budget_report.py -- --spec assets/<name>/spec.json
  MCP: import budget_report; print(budget_report.run(spec="assets/<name>/spec.json"))
Result JSON: ok, class, parts [{name, tris, budget, left}], total {tris, spec_max, class_max}, errors, warnings.
"""
import json
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import export_glb  # noqa: E402  (also puts blender-core/scripts on sys.path)
import _bpyx as bx  # noqa: E402
import validate_spec  # noqa: E402

SUBDIVISION = {"SUBSURF", "MULTIRES"}


def run(spec="", **_):
    bx.object_mode()
    bpy.context.view_layer.update()
    errs, warns = [], []

    def e(code, where, msg):
        errs.append({"code": code, "where": where, "msg": msg})

    def w(code, where, msg):
        warns.append({"code": code, "where": where, "msg": msg})

    path = os.path.abspath(bpy.path.abspath(spec))
    data = json.loads(open(path, encoding="utf-8").read())
    check = validate_spec.validate(data, check_files=False)
    if not check["ok"]:
        return {"ok": False, "errors": [{"code": "spec_invalid", "where": path,
                                         "msg": "fix the spec first: python pipeline/scripts/validate_spec.py"}]
                + check["errors"], "warnings": []}
    limits = check["summary"]["class_limits"]
    by_name = {p["name"]: p for p in data["parts"]}
    obs = {o.name: o for o in export_glb._gather(None)}

    parts = []
    for p in data["parts"]:
        ob = obs.get(p["name"])
        if ob is None:
            e("missing_part", p["name"], "no visible mesh object with this exact name")
            parts.append({"name": p["name"], "tris": 0, "budget": p["tri_budget"], "left": p["tri_budget"]})
            continue
        tris = bx.mesh_tris(ob)
        parts.append({"name": p["name"], "tris": tris, "budget": p["tri_budget"], "left": p["tri_budget"] - tris})
        if tris > p["tri_budget"]:
            e("part_over_budget", p["name"], f"{tris} tris > budget {p['tri_budget']}; simplify or move detail to a bake")
    for name, ob in obs.items():
        if name not in by_name:
            w("extra_object", name, "not a spec part; rename it to a part name, join it into one, or hide it")
        for m in ob.modifiers:
            if m.type in SUBDIVISION and m.show_render:
                e("subdivision", name, f"modifier '{m.name}' ({m.type}): not allowed, it multiplies tris")
            elif m.type == "BEVEL" and m.show_render and m.segments > limits["bevel_segments_max"]:
                e("bevel_segments", name, f"bevel '{m.name}' has {m.segments} segments > "
                  f"{limits['bevel_segments_max']} for '{data['asset_class']}'")
            elif m.type == "DECIMATE" and m.show_render:
                w("decimate_used", name, "decimation is the last resort: try fewer segments, dissolving flat loops, "
                  "or baking detail first")

    total = sum(bx.mesh_tris(o) for o in obs.values())
    if total > data["tri_budget_total"]:
        e("over_total", "scene", f"{total} tris > spec tri_budget_total {data['tri_budget_total']}")
    if total > limits["tris_max"]:
        e("over_class_budget", "scene", f"{total} tris > {limits['tris_max']} for '{data['asset_class']}'")
    mats = {s.material.name for o in obs.values() for s in o.material_slots if s.material}
    if len(mats) > limits["materials_max"]:
        w("many_materials", "scene", f"{len(mats)} materials > {limits['materials_max']}; each adds a draw call")
    return {"ok": not errs, "class": data["asset_class"], "parts": parts,
            "total": {"tris": total, "spec_max": data["tri_budget_total"], "class_max": limits["tris_max"]},
            "errors": errs, "warnings": warns}


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--spec", required=True)
    try:
        result = run(**vars(p.parse_args(bx.argv())))
    except Exception as ex:  # report, don't dump a traceback into agent context
        result = {"ok": False, "errors": [{"code": "exception", "where": "", "msg": f"{type(ex).__name__}: {ex}"}]}
    bx.emit(result)
    if bpy.app.background and not result["ok"]:
        sys.exit(1)
