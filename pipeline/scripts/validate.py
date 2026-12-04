#!/usr/bin/env python3
"""Validate an exported asset against its spec.json and pipeline/budgets.json. Pass/fail per gate.

Host Python 3.9+ (no bpy). Reads assets/<name>/<name>.raw.glb (one node per part, from export_glb.py)
and assets/<name>/<name>.glb (optimized, from optimize.py). glTF-Validator runs on both: the raw file
gets full checks; the final file's compressed geometry (Meshopt/Draco) can't be decoded by the
validator, which it reports as unsupported_extensions.
Gates: spec, gltf_validator_raw, gltf_validator_final, parts_present, transforms_applied, empty_nodes,
normals, unused_materials, tris, textures, glb_size, scale, origin.
Checks that only warn: draw_calls (over materials_max), extra_nodes.

Usage:
  python pipeline/scripts/validate.py assets/<name>/spec.json [--raw path.raw.glb] [--final path.glb]
Prints one JSON line: {ok, failed: [gate names], gates: [{gate, ok, value, limit, msg}], warnings, summary}.
Exit code: 0 all gates pass, 1 a gate failed, 2 inputs missing or unreadable.
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import budgets  # noqa: E402
import glb  # noqa: E402
import validate_spec  # noqa: E402

VALIDATOR = pathlib.Path(__file__).resolve().parent / "gltf_validate.mjs"
SCALE_TOL = 0.10   # ±10% per axis vs spec dimensions
ORIGIN_TOL = 0.01  # fraction of the asset's size


def gltf_validator(path):
    node = shutil.which("node")
    if not node:
        return {"ok": False, "error": "Node.js not found; needed for glTF-Validator"}
    p = subprocess.run([node, str(VALIDATOR), str(path)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    try:
        return json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        tail = (p.stderr or p.stdout).strip().splitlines()[-5:]
        return {"ok": False, "error": "glTF-Validator did not run (pnpm install in the project?)", "log_tail": tail}


def _gate(gates, name, ok, value=None, limit=None, msg=""):
    gates.append({"gate": name, "ok": bool(ok), "value": value, "limit": limit, "msg": "" if ok else msg})


def run(spec_path, raw=None, final=None):
    spec_path = pathlib.Path(spec_path)
    spec = json.loads(spec_path.read_text("utf-8"))
    name = spec.get("name", "")
    raw = pathlib.Path(raw or spec_path.parent / f"{name}.raw.glb")
    final = pathlib.Path(final or spec_path.parent / f"{name}.glb")
    missing = [str(p) for p in (raw, final) if not p.is_file()]
    if missing:
        return {"ok": False, "error": f"missing {missing}: run export_glb.py and optimize.py first"}, 2
    gates, warns = [], []

    sv = validate_spec.validate(spec, check_files=False)
    _gate(gates, "spec", sv["ok"], msg=f"spec invalid: {[e['code'] for e in sv['errors']]}")
    if not sv["ok"]:
        return {"ok": False, "failed": ["spec"], "gates": gates, "warnings": warns}, 1
    limits = budgets.for_class(spec["asset_class"])

    for label, path in (("gltf_validator_raw", raw), ("gltf_validator_final", final)):
        v = gltf_validator(path)
        _gate(gates, label, v.get("ok"), v.get("errors"), 0,
              v.get("error") or f"{v.get('errors')} errors: {[m['code'] for m in v.get('messages', [])][:5]}")
        if v.get("unsupported_extensions"):
            warns.append(f"{label}: not checked by the validator: {v['unsupported_extensions']}")

    rdoc, _ = glb.read(raw)
    fdoc, fbin = glb.read(final)
    rs, fs = glb.summary(rdoc), glb.summary(fdoc)

    parts = [p["name"] for p in spec["parts"]]
    absent = [p for p in parts if p not in rs["nodes"]]
    required = {d["part"] for d in spec["details"] if d["required"]}
    _gate(gates, "parts_present", not absent, absent, [],
          f"spec parts missing from {raw.name}: {absent}" + (" (required features!)" if required & set(absent) else ""))
    extra = [n for n in rs["nodes"] if n not in parts]
    if extra:
        warns.append(f"extra_nodes: {extra} are not spec parts")

    _gate(gates, "transforms_applied", not rs["nodes_with_transform"], rs["nodes_with_transform"], [],
          "nodes with unapplied transforms (re-export with export_glb.py)")
    empty = sorted(set(rs["empty_nodes"]) | set(fs["empty_nodes"]))
    _gate(gates, "empty_nodes", not empty, empty, [], "empty nodes (no mesh, no children)")
    _gate(gates, "normals", rs["has_normals"] and fs["has_normals"], None, None, "a primitive has no NORMAL")
    unused = sorted(set(glb.unused_materials(rdoc)) | set(glb.unused_materials(fdoc)))
    _gate(gates, "unused_materials", not unused, unused, [], "materials no primitive uses")

    tri_limit = min(spec["tri_budget_total"], limits["tris_max"])
    _gate(gates, "tris", fs["tris"] <= tri_limit, fs["tris"], tri_limit,
          f"{fs['tris']} tris > {tri_limit} (spec total / class max)")

    max_size = spec["texture_budget"]["max_size"]
    bad = []
    for img in glb.images(fdoc, fbin):
        w, h = img["size"] or (0, 0)
        if not (w and h and w & (w - 1) == 0 and h & (h - 1) == 0 and max(w, h) <= max_size):
            bad.append({"image": img["name"], "mime": img["mime"], "size": img["size"]})
    _gate(gates, "textures", not bad, bad, f"power of two, <= {max_size}",
          "textures not power-of-two or over the spec max_size (unknown formats count as bad)")

    size = final.stat().st_size
    _gate(gates, "glb_size", size <= limits["glb_bytes_max"], size, limits["glb_bytes_max"],
          f"{size} bytes > {limits['glb_bytes_max']} for '{spec['asset_class']}'")

    bounds = rs["bounds"]
    dims_spec = spec["dimensions_m"]
    if bounds is None:
        _gate(gates, "scale", False, None, None, "cannot measure bounds (node transforms present)")
        _gate(gates, "origin", False, None, None, "cannot measure bounds (node transforms present)")
    else:
        (x0, y0, z0), (x1, y1, z1) = bounds
        # glTF +Y up: spec x = glTF x, spec z (height) = glTF y, spec y (depth) = glTF z
        dims = {"x": x1 - x0, "y": z1 - z0, "z": y1 - y0}
        off = {k: round(dims[k] / dims_spec[k] - 1, 3) for k in "xyz"}
        _gate(gates, "scale", all(abs(v) <= SCALE_TOL for v in off.values()),
              {k: round(v, 4) for k, v in dims.items()}, {k: dims_spec[k] for k in "xyz"},
              f"size off by {off} (allowed ±{SCALE_TOL:.0%} per axis)")
        center = {"x": (x0 + x1) / 2, "y": (z0 + z1) / 2, "z": (y0 + y1) / 2}
        if spec["origin"] == "base_center":
            center["z"] = y0
        tol = ORIGIN_TOL * max(dims.values())
        _gate(gates, "origin", all(abs(v) <= tol for v in center.values()),
              {k: round(v, 4) for k, v in center.items()}, f"0 ± {tol:.4f}",
              f"origin is not at the {spec['origin']} (re-export with export_glb.py)")

    calls = glb.draw_calls(fdoc)
    if calls > limits["materials_max"]:
        warns.append(f"draw_calls: {calls} > {limits['materials_max']} (one per material is the target)")
    failed = [g["gate"] for g in gates if not g["ok"]]
    summary = {"tris": fs["tris"], "draw_calls": calls, "bytes": size, "materials": fs["materials"],
               "images": glb.images(fdoc, fbin), "extensions": fs["extensions_used"]}
    return {"ok": not failed, "failed": failed, "gates": gates, "warnings": warns, "summary": summary}, (1 if failed else 0)


def main(argv):
    pos = [a for i, a in enumerate(argv) if not a.startswith("--") and (i == 0 or argv[i - 1] not in ("--raw", "--final"))]
    if len(pos) != 1:
        print(__doc__)
        return 2
    opt = lambda k: argv[argv.index(k) + 1] if k in argv else None  # noqa: E731
    try:
        report, code = run(pos[0], raw=opt("--raw"), final=opt("--final"))
    except (OSError, ValueError, KeyError) as ex:
        report, code = {"ok": False, "error": f"{type(ex).__name__}: {ex}"}, 2
    print(json.dumps(report, default=list))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
