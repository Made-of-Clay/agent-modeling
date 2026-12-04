"""Build scenes in Blender and run budget_report.run() on each. One Blender launch for all cases.

Usage: blender -b --factory-startup -P blender_budget_cases.py -- <out_dir>
Emits one @@JSON@@ line: {case_name: result_dict}.
"""
import json
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import budget_report  # noqa: E402
import _bpyx as bx  # noqa: E402
from blender_export_cases import cube, material, reset  # noqa: E402

SPEC = {
    "schema_version": 1, "name": "crate", "asset_class": "prop",
    "dimensions_m": {"x": 1, "y": 1, "z": 1}, "origin": "base_center",
    "views": [{"image": "front.png", "view": "front"}],
    "parts": [
        {"name": "Body", "tier": 1, "primitive": "cube", "position": [0, 0, 0.5], "size": [1, 1, 1],
         "tri_budget": 12, "material": "M_Wood"},
        {"name": "Handle", "tier": 2, "primitive": "cube", "position": [0.4, 0, 0.5], "size": [0.1, 0.1, 0.1],
         "tri_budget": 24, "material": "M_Wood", "mirror_x": True},
    ],
    "materials": [{"name": "M_Wood", "base_color": "#8B5A2B", "color_source": "sampled",
                   "roughness": 0.7, "metallic": 0, "needs_texture": False}],
    "details": [], "tri_budget_total": 60, "texture_budget": {"max_size": 0, "count": 0},
}


def scene(handle_name="Handle"):
    m = material("M_Wood")
    body = cube("Body", m)
    handle = cube(handle_name, m, loc=(0.4, 0, 0))
    handle.modifiers.new("Mirror", "MIRROR")
    return body, handle


def spec_file(out, **changes):
    path = os.path.join(out, f"spec_{len(os.listdir(out))}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({**SPEC, **changes}, f)
    return path


def case_within_budget(out):
    scene()
    return budget_report.run(spec=spec_file(out))


def case_subdivision(out):
    body, _ = scene()
    body.modifiers.new("Subd", "SUBSURF").levels = 1
    return budget_report.run(spec=spec_file(out))


def case_bevel_segments(out):
    body, _ = scene()
    bevel = body.modifiers.new("Bevel", "BEVEL")
    bevel.segments, bevel.width = 3, 0.02
    return budget_report.run(spec=spec_file(out))


def case_missing_and_extra(out):
    scene(handle_name="Cube")
    return budget_report.run(spec=spec_file(out))


def case_decimate(out):
    body, _ = scene()
    body.modifiers.new("Decimate", "DECIMATE").ratio = 1.0
    return budget_report.run(spec=spec_file(out))


def case_over_total(out):
    scene()
    cube("Lid", material("M_Wood"))
    return budget_report.run(spec=spec_file(out, tri_budget_total=40))


def case_invalid_spec(out):
    scene()
    return budget_report.run(spec=spec_file(out, tri_budget_total=4000))


def main():
    out = bx.argv()[0]
    results = {}
    for name, fn in [(k, v) for k, v in globals().items() if k.startswith("case_")]:
        reset()
        try:
            results[name[5:]] = fn(out)
        except Exception as ex:
            results[name[5:]] = {"ok": False, "crash": f"{type(ex).__name__}: {ex}"}
    bx.emit(results)


if __name__ == "__main__":
    main()
