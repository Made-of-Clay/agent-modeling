#!/usr/bin/env python3
"""Validate an asset spec.json against pipeline/schemas/spec.schema.json plus cross-field rules.

Stdlib only (host Python 3.9+). Enforces the JSON Schema subset the spec schema uses, so the schema file
stays the single source of truth for field shapes. Rules beyond the schema (budget sums, references,
bounds, texture consistency) are checked only after the schema passes.

Usage:
  python validate_spec.py assets/<name>/spec.json            # also checks view images exist
  python validate_spec.py spec.json --skip-files             # skip image existence checks
  python validate_spec.py spec.json --schema other.schema.json
Class limits (tris, texture size/sets, materials) come from pipeline/budgets.json.
Prints one JSON report: {"ok", "errors": [{code, path, msg}], "warnings": [...], "uncertain": [paths], "summary"}.
Exit code: 0 valid, 1 invalid, 2 file unreadable / not JSON.
"""
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from schema_lite import check  # noqa: E402
import budgets  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "pipeline" / "schemas" / "spec.schema.json"
SILHOUETTE_VIEWS = {"front", "back", "left", "right", "top"}
BOUNDS_TOL = 0.01  # fraction of overall dimensions
MAX_PARTS_WARN = {"prop": 12, "background": 12}

GENERIC_NAME = re.compile(
    r"^(cube|cylinder|cone|sphere|uv_?sphere|ico_?sphere|torus|plane|circle|mesh|shape|part|object|obj|item|"
    r"thing|group|empty|new|test|temp)[_.]?\d*$", re.I)
PART_STYLE = re.compile(r"^[A-Z][A-Za-z0-9]*(_[LR])?$")  # PascalCase, optional _L/_R side suffix
SIDE_WORD = re.compile(r"([a-z0-9](Left|Right|L|R)|_(Left|Right))$")
MATERIAL_STYLE = re.compile(r"^M_[A-Z0-9]")


def _class_limits(spec, limits, e):
    cls, tb = spec["asset_class"], spec["texture_budget"]
    checks = [("tri_budget_total", spec["tri_budget_total"], "tris_max"),
              ("texture_budget.max_size", tb["max_size"], "texture_max_size"),
              ("texture_budget.count", tb["count"], "texture_sets_max")]
    for field, value, key in checks:
        if value > limits[key]:
            e("over_class_budget", f"$.{field}",
              f"{value} > {limits[key]} ({key} for '{cls}' in pipeline/budgets.json)")


def _rules(spec, errs, warns, limits):
    def e(code, path, msg):
        errs.append({"code": code, "path": path, "msg": msg})

    def w(code, path, msg):
        warns.append({"code": code, "path": path, "msg": msg})

    parts, mats, details = spec["parts"], spec["materials"], spec["details"]
    for kind, items in (("parts", parts), ("materials", mats)):
        seen = set()
        for i, it in enumerate(items):
            if it["name"] in seen:
                e("duplicate_name", f"$.{kind}[{i}].name", f"'{it['name']}' is used twice")
            seen.add(it["name"])
    part_names = {p["name"] for p in parts}
    mat_by_name = {m["name"]: m for m in mats}

    _class_limits(spec, limits, e)
    planned = sum(p["tri_budget"] for p in parts)
    if planned > spec["tri_budget_total"]:
        e("tri_budget_exceeded", "$.parts",
          f"part tri_budget sum {planned} > tri_budget_total {spec['tri_budget_total']}")
    if not any(p["tier"] == 1 for p in parts):
        e("no_tier1_part", "$.parts", "at least one part must be tier 1 (primary mass)")

    for i, p in enumerate(parts):
        path = f"$.parts[{i}]"
        if p["material"] not in mat_by_name:
            e("unknown_material", f"{path}.material", f"'{p['material']}' is not in materials[]")
        (px, py, pz), (sx, sy, sz) = p["position"], p["size"]
        if not all(0 < s <= 1 + BOUNDS_TOL for s in (sx, sy, sz)):
            e("part_out_of_bounds", f"{path}.size", "each size ratio must be in (0, 1]")
        elif (abs(px) + sx / 2 > 0.5 + BOUNDS_TOL or abs(py) + sy / 2 > 0.5 + BOUNDS_TOL
              or pz - sz / 2 < -BOUNDS_TOL or pz + sz / 2 > 1 + BOUNDS_TOL):
            e("part_out_of_bounds", f"{path}.position",
              "part extends outside the overall dimensions (x, y in [-0.5, 0.5], z in [0, 1])")
        if p.get("mirror_x") and abs(px) < sx / 2:
            w("mirror_on_center", f"{path}.mirror_x", "mirrored part overlaps its mirror; place it off-center or drop mirror_x")
        if p["tier"] == 3:
            w("tier3_geometry", path, "tier 3 detail is usually cheaper as a bake; keep it as geometry only if it changes the silhouette")

    for i, p in enumerate(parts):
        n, path = p["name"], f"$.parts[{i}].name"
        if GENERIC_NAME.match(n):
            w("generic_name", path, f"'{n}' says nothing about the part; name what it is (Handle, Lid, LegFront)")
        elif SIDE_WORD.search(n):
            w("side_naming", path, f"'{n}': mark sides with a _L / _R suffix (Handle_L), or use mirror_x on one part")
        elif not PART_STYLE.match(n):
            w("name_style", path, f"'{n}': use PascalCase (LidHinge); only _L / _R may follow an underscore")
        if n.endswith(("_L", "_R")):
            other = n[:-1] + ("R" if n.endswith("_L") else "L")
            if p.get("mirror_x"):
                w("mirror_with_side_name", path, f"'{n}' has mirror_x, so it covers both sides; drop the side suffix")
            elif other not in part_names:
                w("unpaired_side", path, f"'{n}' has no '{other}' part")
    for i, m in enumerate(mats):
        if not MATERIAL_STYLE.match(m["name"]):
            w("material_style", f"$.materials[{i}].name", f"'{m['name']}': start the name after M_ with a capital (M_Wood)")

    used = {p["material"] for p in parts}
    for i, m in enumerate(mats):
        if m["name"] not in used:
            e("unused_material", f"$.materials[{i}]", f"'{m['name']}' is not used by any part")
        if m["color_source"] == "estimated" and not m.get("uncertain"):
            e("estimated_not_uncertain", f"$.materials[{i}]", "estimated colors must set \"uncertain\": true")
    if len(mats) > limits["materials_max"]:
        w("many_materials", "$.materials", f"{len(mats)} materials > {limits['materials_max']} for "
          f"'{spec['asset_class']}'; each adds a draw call, so merge into one texture set if you can")
    limit = MAX_PARTS_WARN.get(spec["asset_class"])
    if limit and len(parts) > limit:
        w("many_parts", "$.parts", f"{len(parts)} parts for a {spec['asset_class']}; consider fewer, larger parts")

    tb = spec["texture_budget"]
    if tb.get("vertex_colors") and limits and not limits.get("vertex_colors_ok"):
        e("vertex_colors_not_allowed", "$.texture_budget.vertex_colors",
          f"vertex colors aren't allowed for '{spec['asset_class']}' (vertex_colors_ok in pipeline/budgets.json)")
    if (tb["count"] == 0) != (tb["max_size"] == 0):
        e("texture_budget_inconsistent", "$.texture_budget", "count and max_size must both be 0 or both be > 0")
    if any(m["needs_texture"] for m in mats) and tb["count"] == 0:
        e("texture_without_budget", "$.texture_budget", "a material needs a texture but texture_budget.count is 0")
    for i, d in enumerate(details):
        path = f"$.details[{i}]"
        if d["part"] not in part_names:
            e("unknown_part", f"{path}.part", f"'{d['part']}' is not in parts[]")
            continue
        if d["method"] in ("bake", "texture"):
            mat = mat_by_name.get(next(p["material"] for p in parts if p["name"] == d["part"]))
            if mat and not mat["needs_texture"]:
                e("bake_without_texture", path,
                  f"method '{d['method']}' needs a texture, but material '{mat['name']}' has needs_texture false")

    views = [v["view"] for v in spec["views"]]
    if not SILHOUETTE_VIEWS & set(views):
        w("no_silhouette_view", "$.views", "no front/back/left/right/top view; silhouette compare will be skipped")
    for v in sorted({v for v in views if views.count(v) > 1}):
        w("duplicate_view", "$.views", f"view '{v}' appears more than once")


def _uncertain(spec):
    out = ["$.dimensions_m"] if spec.get("dimensions_m", {}).get("uncertain") else []
    for key in ("views", "parts", "materials", "details"):
        out += [f"$.{key}[{i}]" for i, it in enumerate(spec.get(key, []))
                if isinstance(it, dict) and it.get("uncertain")]
    return out


def validate(spec, spec_dir=None, check_files=True, schema=None, budgets_path=None):
    """Return a report dict. spec_dir is where view image paths resolve (None skips file checks)."""
    schema = schema or json.loads(SCHEMA_PATH.read_text("utf-8"))
    errs, warns, limits = [], [], None
    errs += check(spec, schema)
    if not errs:
        try:
            limits = budgets.for_class(spec["asset_class"], budgets_path)
        except budgets.BudgetError as ex:
            errs.append({"code": "budgets_invalid", "path": "pipeline/budgets.json", "msg": str(ex)})
    if not errs:
        _rules(spec, errs, warns, limits)
        if check_files and spec_dir is not None:
            for i, v in enumerate(spec["views"]):
                if not (pathlib.Path(spec_dir) / v["image"]).is_file():
                    errs.append({"code": "missing_image", "path": f"$.views[{i}].image",
                                 "msg": f"'{v['image']}' not found next to the spec"})
    unc = _uncertain(spec) if isinstance(spec, dict) else []
    summary = {}
    if not any(x["code"] == "schema" for x in errs):
        summary = {"tris_planned": sum(p["tri_budget"] for p in spec["parts"]),
                   "tri_budget_total": spec["tri_budget_total"], "parts": len(spec["parts"]),
                   "materials": len(spec["materials"]), "uncertain_count": len(unc), "class_limits": limits}
    return {"ok": not errs, "errors": errs, "warnings": warns, "uncertain": unc, "summary": summary}


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    if not args:
        print(__doc__)
        return 2
    schema = None
    if "--schema" in argv:
        schema = json.loads(pathlib.Path(argv[argv.index("--schema") + 1]).read_text("utf-8"))
        args = [a for a in args if a != argv[argv.index("--schema") + 1]]
    path = pathlib.Path(args[0])
    try:
        spec = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError) as ex:
        code = "invalid_json" if isinstance(ex, ValueError) else "unreadable"
        print(json.dumps({"ok": False, "errors": [{"code": code, "path": "$", "msg": str(ex)}]}))
        return 2
    report = validate(spec, spec_dir=path.parent, check_files="--skip-files" not in argv, schema=schema)
    print(json.dumps(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
